# Twiggy Genie

A food ordering assistant for six Indian cities. This first milestone provides a read-only FastAPI catalogue, a relational schema and shared filtering rules. Authentication, checkout, the remote MCP endpoint, evaluations and the web agent are still pending.

## Local setup

Use Python 3.12 and run these commands in the repository root.

```sh
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m app.seed
uvicorn app.main:app
```

On Windows PowerShell activate with `.\.venv\Scripts\Activate.ps1`. The default database is a local SQLite file. To use PostgreSQL, copy `.env.example` to `.env`, set `DATABASE_URL` to a PostgreSQL connection string, and run the seed command before starting the API. Keep credentials local. Seed inserts missing IDs only. It leaves existing records alone.

## Try the API

```sh
curl http://127.0.0.1:8000/health
curl 'http://127.0.0.1:8000/api/restaurants?city=Bangalore&diet=veg&allergens=nuts&max_price=300&limit=2'
curl 'http://127.0.0.1:8000/api/restaurants/R001/menu?diet=jain&allergens=gluten'
```

Interactive API docs are at [localhost:8000/docs](http://localhost:8000/docs).

- Search requires a city. Optional filters include a dish or restaurant name substring, cuisine, minimum restaurant rating, vegetarian only, dish price ceiling in rupees, maximum ETA and spice range (0 to 5). Search lists open restaurants by rating, then up to three eligible dishes per restaurant by rating, price and ID.
- With opening hours enabled, an empty search between 02:00 and 10:00 IST is expected. Opening is inclusive and closing is exclusive. Setting `ENFORCE_OPEN_HOURS=false` for local experiments skips the clock check only. A disabled restaurant stays closed.
- Menus show all dishes with eligibility and a reason when blocked. Eligibility covers dietary restrictions. Availability is a separate restaurant flag. Raw descriptions stay out of API responses.
- The temporary query profile defaults to `diet=nonveg` (all types) with no exclusions. Other diets are `veg`, `jain` and `eggetarian`. Repeat `allergens` or use commas. Request exclusions in `exclude_allergens` are additive. Unknown allergens return 422. The checks use the supplied dish labels only.
- Until user coordinates are available, the delivery point is the mean of all restaurant coordinates in the city. ETA rounds up preparation time plus three minutes per kilometre of great-circle distance, assuming 20 km/h.
- The original [dataset](data/README.md) includes 120 restaurants, 3,000 dishes and 40 sample intents. Some descriptions contain deliberately untrusted text.

## Verify

```sh
pytest -q
ruff check .
ruff format --check .
```

Tests use an isolated SQLite database and a fixed IST clock. They include every dish against each individual allergen and diet before the top-three cutoff, and compile the schema for the PostgreSQL dialect. These are local tests, separate from the future end-to-end ordering evaluations.
