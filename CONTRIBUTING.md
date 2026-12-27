# Contributing

## Publishing an operational area

Operators should publish and update their operational areas with the **[Operational Area Submission Tool](https://utmverse.github.io/operational-area-map/submit.html)**. Never edit or submit another operator's data.

For the Beta:

1. Open the submission tool. If your deployment is private, sign in with the GitHub account that has access to the repository.
2. Draw a polygon, rectangle or circle, or upload GeoJSON, KML or KMZ files. You do not need to write GeoJSON yourself.
3. Enter the Operator ID, Site / Area ID and Metro / Locality, plus the optional coordination contact and effective dates. Use the correct Operator ID and Site ID (see [Operator ID and Site ID](#operator-id-and-site-id)).
4. Tick both confirmations: that the submission contains only the minimum necessary information, and that you are authorized to publish it on behalf of the operator.
5. Click **Open GitHub Submission**, review the prefilled GitHub Issue, and click **Create issue**. If an uploaded area is too detailed for a prefilled link, the tool gives you text to copy into the Issue instead (see [Uploading files](docs/operator-guide.md#uploading-files)).
6. GitHub Actions turns the Issue into a Pull Request, comments on the Issue with a link to it, and closes the Issue.
7. Automated validation runs on the Pull Request. It checks the schema and the geometry, and that the file name and folder match the Site ID and Operator ID.
8. If validation passes, the Pull Request is merged automatically and the map is rebuilt and republished.

No one reviews a submission before it is published, so check the area and every field carefully before you create the Issue.

Potential overlap with other areas is worked out when the map is rebuilt. It is shown on the map for awareness only and does not block publication.

### When a submission is not published

- **Nothing changed:** if the area is already published with exactly the same data, no Pull Request is created. The Issue is closed with a link to the published file.
- **Already in progress:** if an open Pull Request already changes the same area (same Operator ID and Site ID), no second Pull Request is created. The Issue is closed with a link to the open Pull Request.
- **Validation fails:** the Pull Request stays open and is not merged. While it is open, later submissions for the same area are turned away as already in progress, so ask a maintainer to close it before you submit again.
- **Processing fails**, for example because the geometry is invalid and cannot be repaired automatically: no Pull Request is created and the Issue stays open. The error is shown in the workflow run on the repository's **Actions** tab. Correct the problem and submit again.

## Operator ID and Site ID

It is important to use the proper Operator ID and Site ID. Together they identify an operational area, and each area is stored at:

```text
operational-areas/<Operator ID>/<Site ID>.geojson
```

Because submissions are published automatically, a wrong ID goes straight onto the map. The map, the area list and overlap reports show both IDs as you enter them, and other operators rely on them to tell who an area belongs to.

- **Use your own Operator ID, spelled the same way every time.** Check the map for the Operator ID your organization already uses and enter it exactly as shown. IDs that differ only in spacing, such as `Operator-001` and `Operator -001`, are stored in the same folder but appear on the map as two different names. Never submit under another operator's ID: the submission would add to or replace that operator's areas.
- **Give each of your areas its own Site ID.** A Site ID only needs to be unique within your own Operator ID. Other operators can use the same Site ID without affecting your area; for example, `DAL3` is published by three different operators. Use a new Site ID for a new area.
- **Reuse a Site ID only to update that same area.** A submission with an Operator ID and Site ID that are already published replaces the whole published record. Anything you leave out, such as the coordination contact or effective dates, is removed, so include everything you want to keep.
- **Keep the spelling identical, including case.** `OPERATOR-001` and `Operator-001` are different operators, and `SJC-NORTH-1` and `SJC-NORTH-01` are different sites. A difference like this creates a separate area instead of updating the existing one, and the existing area stays published.
- **Use only unaccented letters (A–Z), numbers and hyphens**, for example `OPERATOR-001` and `SJC-NORTH-01`. Spaces and most other symbols become hyphens in the file name, so `South Bay 01` is stored as `South-Bay-01.geojson` but appears on the map as `South Bay 01`. This also means `South Bay 01` and `South-Bay-01` count as the same site. Accented letters such as `ü` cause the submission's Pull Request to fail validation.

### Renaming, moving or removing an area

The submission tool can add and update areas, but it cannot remove them. Submitting under a different Site ID, whether to rename an area or because of a typo, publishes a second area and leaves the old one on the map. If the two areas overlap, the map also flags them as a potential overlap with each other, because the overlap check includes your own areas.

To remove an area, open an Issue asking a maintainer to delete it, and give its Operator ID and Site ID.

If you published an area with a wrong ID, submit it again with the correct IDs, then ask a maintainer to remove the wrong one. If the wrong ID replaced an existing area, a maintainer can restore the earlier version from the repository history.

## Data principle

Only publish the minimum information needed for operational-area awareness.

Do not include detailed flight plans, routes, customers, volumes, or other commercially sensitive operational information.
