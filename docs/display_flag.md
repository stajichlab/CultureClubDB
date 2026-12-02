# The 2014 internal records: a display flag

All sources are merged into one dataset keyed on the normalized accession. Each record lists the sources it appears in
(`sources`) and a `group`: `public` if any public catalog has it, `internal` if only the 2014 export does. The page has a toggle,
"Include NRRL 2014 internal records" (default off), that shows or hides the `internal` group.

The toggle controls display only. The flagged records are in the data the browser downloads. To keep them out of a deployed bundle,
build with `--exclude-nonpublic`: the internal CSV is not read, and no internal record, field or provenance row is written.
Which build gets deployed is the owner's decision.
