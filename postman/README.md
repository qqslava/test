# Postman API test suite

`shop.postman_collection.json` is a full API test suite: 313 requests in 13 folders,
~1700 assertions per run. It runs end to end on its own: creates its data with unique names,
walks every endpoint, then deletes what it created. Running it again and again on the same
database is safe.

| File | What it is |
|---|---|
| `shop.postman_collection.json` | the collection |
| `local.postman_environment.json` | environment for the local stack: `baseUrl`, `mailpitUrl`, admin credentials |
| `fixtures/` | files for upload tests: a real PNG, a PNG named `.txt`, a text file, broken CSVs |
| `results/` | Newman reports (git-ignored) |

## Run it

**From the terminal** (Newman in Docker, nothing to install):

```bash
./shop.sh postman                        # whole suite, JUnit report in postman/results/
./shop.sh postman --folder "08 Orders"   # extra args go to newman
```

**In the Postman app:**

1. **Import** both JSON files, pick the **shop local** environment (top right).
2. **Settings → General → Working directory** = this `postman` folder, so upload requests
   find `fixtures/…` (otherwise reselect the file in the request's **Body** tab).
3. The admin from the environment must exist: `./shop.sh admin e2e-admin@shop.local e2e-admin-password`
   (`./shop.sh postman` and `./shop.sh e2e` create it for you).
4. Right-click the collection → **Run collection** → **Run**.

Folders pass ids to each other through collection variables (`p1Id`, `order1Id`…), so run the
collection as a whole or start from **00 Setup**. A single request can be sent by hand once
Setup has run.

## What's covered

| Folder | Highlights |
|---|---|
| 00 Setup | health/readiness, admin login, two fresh customers (A with a name, B without) |
| 01 Auth | duplicate/case-insensitive emails, password length boundaries (7/8/128/129), no user enumeration, garbage/tampered/`alg=none`/wrongly-signed JWTs, refresh token rotation and reuse, idempotent logout |
| 02 Categories | 3-level tree, breadcrumbs, moving between parents, cycle protection, slug rules |
| 03 Brands, 04 Characteristics | uniqueness, length limits, immutable attribute code, null handling |
| 05 Products | creation defaults, 20-case validation matrix, hidden products, search (description, brand, slug, case, `%`/`_` literals), every filter, every sort, paging with no overlaps, **facets** (counts ignore their own filter), discount math, PATCH null semantics |
| 06 Product images | upload, public URL, type sniffing (PNG named `.txt` accepted, text rejected), reorder, delete |
| 07 Cart | quantity rules, cap 99, stock limits, hidden products marked unavailable, totals add up, checkout blocked with a problem report |
| 08 Orders | checkout validation (Ukrainian phone format), stock reservation and return, privacy (someone else's order = 404), every legal and illegal status transition, price/name snapshots, **emails checked in Mailpit** |
| 09 Reviews | create vs update (201/200), rating average math, masked authors, `is_mine` per viewer, moderation |
| 10 Admin panel | access matrix for every admin endpoint, dashboard numbers, order search (`#id`, email, phone), block/unblock (token dies immediately), promote/demote, self-lockout protection, review moderation, visibility/stock filters, CSV export (BOM, columns) and import (all-or-nothing report) |
| 11 Security and robustness | 404/405, malformed JSON, mass assignment on register, SQL injection in search/category, path traversal, token in query string, Basic auth, HTML stored verbatim |
| 12 Cleanup | in-use deletes refused (409), then everything removed; order history survives product deletion |

Every response also passes the collection-level checks: no 5xx, under 3 s, valid JSON,
errors carry `detail`, 204 has no body. Response bodies are validated against the JSON
schemas from the OpenAPI spec (stored in the `schemaDefs` collection variable).

## Conventions (keep them when adding requests)

- **Names say the expectation**: `Duplicate slug → 409`, `Block B`.
- **Unique data**: anything created uses `{{run}}` in its slug/email (`pm-{{run}}-laptop`), and
  is deleted in **12 Cleanup**. Users can't be deleted through the API, so they stay.
- **Pass ids through collection variables**: `pm.collectionVariables.set("p1Id", pm.response.json().id)`.
- **Matrices** (`… matrix` requests) are data-driven: the Tests tab holds a `CASES` table of
  `[title, method, path, body, expected status, token variable]` and sends each case with
  `pm.sendRequest`. Add a row to add a case.
- **Schema check**: `pm.response.to.have.jsonSchema({ $ref: "#/definitions/ProductOut", definitions: JSON.parse(pm.collectionVariables.get("schemaDefs")) })`.
  After changing the API's response models, refresh them from the running API:
  `python3 postman/update_schemas.py` (then re-import the collection in the app).
- **Emails**: the "Mailpit: …" requests poll `{{mailpitUrl}}/api/v1/search` and retry themselves
  with `postman.setNextRequest` (up to 20 × 1 s). Retries only happen in the Runner/Newman.
