# Employee Kudos

A local Datacom exercise using Python 3 and SQLite. No dependencies outside the standard library.

Run `python app.py` and open http://127.0.0.1:8000. Synthetic sign-ins:

| Role | Username | Password |
|---|---|---|
| Employee | arden | demo-arden |
| Employee | blair | demo-blair |
| Administrator | casey | demo-casey |

Give a colleague kudos as Arden, view it as Blair, then hide or delete it from Casey's Moderation section. The local SQLite file is created on first launch. Set `KUDOS_DB` and `PORT` to change the location and port.

Run `python -m unittest -v`. See [SPECIFICATION.md](SPECIFICATION.md) for requirements and design. This demo is deliberately bound to localhost and is not a production identity system.
