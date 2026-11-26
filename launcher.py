import multiprocessing

if __name__ == "__main__":
    multiprocessing.freeze_support()
    from lucifer3.app import main
    raise SystemExit(main())
