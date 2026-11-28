# Lunar feature knowledge

This database has two layers. `catalogue.json` contains all 9,087 lunar features in the IAU/USGS Gazetteer snapshot downloaded on 2026-11-28: official names, feature types, positions, approximate sizes, naming origins and approval dates. Every row links directly to its Gazetteer record. `feature_articles.json` contains eight separately researched articles, with overview, geology, history, Did you know? facts and seven mission image references. These files are not yet read by the LunarAtlas app. `iau_id` joins the layers and the app's existing Gazetteer cache; names are for display, not identity.

The catalogue was built from the [official Moon nomenclature archive](https://asc-planetarynames-data.s3.us-west-2.amazonaws.com/MOON_nomenclature_center_pts.zip). The archive member's date and DBF SHA-256 are stored in `catalogue.json`, so a future refresh can be identified precisely. The [Gazetteer field definitions](https://planetarynames.wr.usgs.gov/Page/Specifics) explain the coordinates, approximate diameters and approval dates. Dates before mid-September 2006 are year-only in the source and remain year-only here; the importer never presents a placeholder January 1 as a known approval day. The archive contains 7,064 satellite features (mostly lettered craters), which are included in the 9,087 total.

## Browse it

From the repository root, run `python3 lunaratlas/knowledge/browse.py`. It opens a read-only browser on a temporary `127.0.0.1` port. Search all names, feature types and naming origins, filter for researched articles or mission images, and open the cited sources. Press `Ctrl-C` in the terminal to stop it. Use `--no-open` to print the address without opening a browser. The browser reads the JSON directly and does not modify it or change the LunarAtlas app.

## Refresh the catalogue

Download the official Moon archive and run `python3 lunaratlas/knowledge/build_catalogue.py /path/to/MOON_nomenclature_center_pts.zip`. The importer uses only the Python standard library and replaces `catalogue.json` deterministically. It does not change the app's IAU cache. Review the row count and source hash after refreshing, then run the validator. New Gazetteer rows receive basic facts automatically; articles still require separate source review.

## Research articles and images

The database contains four sections per feature: `overview`, `geology`, `history`, and `did_you_know`. Each entry is an original paraphrase with one or more `source_ids` resolving to a direct source URL. Keep each entry to one supported claim or a tightly connected pair of claims. Mark uncertain interpretations in the wording (for example, "may" or "thought to"). The `did_you_know` section is for a memorable, verifiable observation, not an unsourced trivia claim.

Sources must be scientific agencies, mission teams, primary scientific papers or conference abstracts. Record the publisher and page title. The validator admits the four scientific domains currently used; extend it deliberately for a vetted journal or archive. Do not populate an article from a search-result snippet alone; open the cited page and check its context. Do not copy source prose. The IAU catalogue supplies basic nomenclature, not a complete geological account. Blank coverage is preferable to invented or generic content.

`images` holds optional links to mission photographs. Each record includes the source page, direct image URL, mission, acquisition date and its precision, and the source's exact credit line. `credit_line` is the published attribution, not a legal determination of copyright ownership. A web page's publication date or asset upload date is **not** an acquisition date. If the capture date or credit cannot be verified, do not add the image record. Keep the source page link even when a direct image URL is present so a future viewer can show the credit and context. The current records link images; no third-party images are bundled here.

The eight articles cover prominent craters, one mare and one rille. The 9,079 other catalogue entries currently have only Gazetteer facts. Add new articles by IAU ID after checking their sources. More NASA and LROC photographs can be attached as independently verified image records. Do not generate generic geology or trivia for thousands of satellite craters: a feature without a feature-specific scientific source has no researched article yet.

Run `python3 lunaratlas/knowledge/validate.py` from the repository root to check catalogue records, article joins, source references, dates and image metadata. This is a structural check; scientific claims still require editorial review against their linked sources. The image `credit_line` is the source's published attribution; ownership and reuse rights would need a separate check before the app republishes an image.
