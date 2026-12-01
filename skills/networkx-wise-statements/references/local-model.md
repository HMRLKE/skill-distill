# Local model instructions

1. Read the user request, the target accounting year and available portal months. Use the exact YYYY-MM months requested. For a retrospective request without an explicit list, select all complete months in the requested year that are visible in the history. Exclude the open month and any other year. Use each month once.
2. Call the permitted collection operation with those months. `live` uses the existing signed-in Chrome profile and verified Wise schedule link. `replay` exercises the same Download row action with private historical packages and a local test page. The tool validates the Networkx business, full month and currency before it archives to `YYYY/Qn_bankok/Wise/YYYY-MM`.
3. Call `status` with the same full list. Require a successful exit and one verified result per month. Report a blocker if the tool reports an error or any month is missing.
4. Return the result JSON required by the harness. The tool handles the browser and the PDFs.

Send one bare JSON object for the current step. Wait for the tool response before returning the next action.
