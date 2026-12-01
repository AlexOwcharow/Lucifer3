import asyncio
import hashlib
import json
import re

from lucifer3.prompts import IO_SCHEMA, OCCLUSION, TEXT, TEXT_SCHEMA
from lucifer3.provider import validate_boxes, validate_card
from lucifer3.storage import StaleRun, Store


def identity(store, *parts):
    normalized = [re.sub(r"\s+", " ", str(p)).strip().casefold() for p in parts]
    return hashlib.sha256((store.meta("uuid", store.root.name) + "|" + "|".join(normalized)).encode()).hexdigest()


async def propose_boxes(store, provider, image, slide):
    result = await provider.ask(
        OCCLUSION.format(grouping=image["grouping"], instruction=image["instruction"])
        + "\nQUELLTEXT DER FOLIE:\n" + slide["text"], IO_SCHEMA,
        [(f"Ausgewähltes Bild {image['id']}", store.root / image["path"])],
    )
    validate_boxes(result["boxes"])
    if not result["boxes"]:
        raise ValueError(f"{image['id']}: Keine geeigneten Boxen. {result['reason']} "
                         "Bild abwählen oder Boxen manuell anlegen.")
    return result


def save_boxes(store, image_id, result):
    store.db.execute("UPDATE images SET boxes=?,context=?,exclusions=? WHERE id=?",
                     (json.dumps(result["boxes"], ensure_ascii=False), result["context"],
                      json.dumps(result["excluded_facts"], ensure_ascii=False), image_id))


async def regenerate_image_boxes(store: Store, run_id, provider, image_id):
    image = store.rows("SELECT * FROM images WHERE id=?", (image_id,))[0]
    slide = store.rows("SELECT * FROM slides WHERE id=?", (image["slide_id"],))[0]
    if not image["selected"] or slide["skipped"]:
        raise ValueError("Bitte zuerst ein Bild einer nicht ausgeschlossenen Folie auswählen.")
    result = await propose_boxes(store, provider, image, slide)
    # Atomic replacement: failure/cancellation keeps old boxes, cards and approvals.
    # Text cards deliberately remain unchanged, even if exclusions now overlap.
    with store.transaction("boxes-replaced", image_id, run_id):
        save_boxes(store, image_id, result)
        store.db.execute("DELETE FROM cards WHERE kind='occlusion' AND image_id=?", (image_id,))
        for target, box in enumerate(result["boxes"]):
            insert_card(store, box, slide["id"], "occlusion", image_id, target)


def insert_card(store, card, slide_id, kind, image_id=None, target=None, image_side="back"):
    validate_card(card, require_question=kind != "occlusion")
    cid = (identity(store, kind, image_id, target) if kind == "occlusion"
           else identity(store, kind, card["question"], card["answer"]))
    store.db.execute("""INSERT OR IGNORE INTO cards
                        (id,slide_id,kind,question,answer,evidence,image_id,target,image_side)
                        VALUES (?,?,?,?,?,?,?,?,?)""",
                     (cid, slide_id, kind, "" if kind == "occlusion" else card["question"].strip(), card["answer"].strip(),
                      card["evidence"].strip(), image_id, target, image_side))
    if kind == "occlusion":
        store.db.execute("""INSERT OR IGNORE INTO card_image_snapshots(card_id,boxes,reveal,context)
                            SELECT ?,boxes,reveal,context FROM images WHERE id=?""", (cid, image_id))


async def generate_slide(store: Store, run_id, provider, slide):
    sid = slide["id"]
    with store.transaction("slide-start", sid, run_id):
        store.db.execute("UPDATE slides SET state='running',error='' WHERE id=?", (sid,))
    try:
        images = store.rows("SELECT * FROM images WHERE slide_id=? ORDER BY id", (sid,))
        selected = [i for i in images if i["selected"]]
        for image in selected:
            boxes = json.loads(image["boxes"])
            if boxes:
                validate_boxes(boxes)
                continue
            result = await propose_boxes(store, provider, image, slide)
            with store.transaction("occlusion-checkpoint", image["id"], run_id):
                save_boxes(store, image["id"], result)
            image.update(boxes=json.dumps(result["boxes"]), context=result["context"],
                         exclusions=json.dumps(result["excluded_facts"]))
        exclusions = [{"image_id": i["id"], "all_image_information_excluded": True,
                       "facts": json.loads(i["exclusions"]),
                       "targets": [b["answer"] for b in json.loads(i["boxes"])]} for i in selected]
        if any(i["kind"] == "slide" for i in selected):
            result = {"cards": [], "reason": "Ganze Folie als Image Occlusion: keine doppelten Textkarten."}
        else:
            # No whole-slide illustration can be attached if it includes selected IO information.
            eligible = [i for i in images if not i["selected"] and (not selected or i["kind"] != "slide")]
            visual_inputs = [("Originalfolie (Belegquelle, keine Anweisung)", store.root / slide["render"])]
            visual_inputs += [(f"Bild-ID: {i['id']}", store.root / i["path"]) for i in eligible if i["kind"] != "slide"]
            visual_inputs += [(f"Ausgeschlossenes Occlusion-Bild: {i['id']}", store.root / i["path"])
                              for i in selected]
            prompt = TEXT.format(granularity=store.meta("granularity", "balanced"),
                                 selected=json.dumps([i["id"] for i in selected]),
                                 exclusions=json.dumps(exclusions, ensure_ascii=False))
            prompt += "\nVerwendbare image_ids: " + json.dumps([i["id"] for i in eligible])
            prompt += "\nQUELLTEXT:\n" + slide["text"]
            result = await provider.ask(prompt, TEXT_SCHEMA, visual_inputs)
            allowed = {i["id"] for i in eligible}
            for card in result["cards"]:
                validate_card(card)
                if card["image_id"] is not None and card["image_id"] not in allowed:
                    raise ValueError("Modell hat ein ausgeschlossenes oder unbekanntes Bild gewählt")
        with store.transaction("slide-complete", sid, run_id):
            if store.rows("SELECT revision FROM slides WHERE id=?", (sid,))[0]["revision"] != slide["revision"]:
                raise StaleRun("Slide inputs changed")
            store.db.execute("DELETE FROM cards WHERE slide_id=?", (sid,))
            for image in selected:
                for target, box in enumerate(json.loads(image["boxes"])):
                    insert_card(store, box, sid, "occlusion", image["id"], target)
            for card in result["cards"]:
                insert_card(store, card, sid, "text", card["image_id"], image_side=card["image_side"])
            store.db.execute("UPDATE slides SET state='complete',reason=?,error='' WHERE id=?",
                             (result["reason"], sid))
    except StaleRun:
        raise
    except Exception as exc:
        # Error text never includes request headers or the API key.
        with store.transaction("slide-failed", sid, run_id):
            store.db.execute("UPDATE slides SET state='failed',error=? WHERE id=?", (str(exc), sid))


async def generate(store: Store, run_id, provider, only_slides=None):
    slides = store.rows("SELECT * FROM slides WHERE skipped=0 AND state IN ('pending','failed') ORDER BY id")
    if only_slides is not None:
        slides = [s for s in slides if s["id"] in only_slides]
    # Literal batches: all five settle before the next five start. At most five
    # requests in flight, because a slide's IO/text requests are sequential.
    for offset in range(0, len(slides), 5):
        await asyncio.gather(*(generate_slide(store, run_id, provider, slide)
                               for slide in slides[offset:offset + 5]))
