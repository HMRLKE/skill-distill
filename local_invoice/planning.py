"""Mechanical Gmail query rendering; no credentials, calls or model guesses."""
import datetime as dt


def quoted(value):
    return '"' + str(value).replace('"', '\\"') + '"'


def query_plan(spec):
    profile = spec["profile"]
    exclusions = "-in:spam -in:trash -in:drafts"
    if spec.get("mode") == "reconciliation":
        queries = []
        for bank in spec.get("bank_requests", []):
            booking = dt.date.fromisoformat(bank["booking_date"])
            start = booking - dt.timedelta(days=45)
            end = booking + dt.timedelta(days=8)
            supplier = quoted(bank["supplier"])
            amount = str(bank["amount"]).lstrip("+-")
            queries.append(f'after:{start} before:{end} {{{supplier} {amount} {amount.replace(".", ",")}}} {exclusions}')
            if bank.get("document_number"):
                queries.append(f'after:{start} before:{end} {quoted(bank["document_number"])} {exclusions}')
        return list(dict.fromkeys(queries))
    begin = dt.date.fromisoformat(spec["period"] + "-01")
    # Gmail after: is exclusive. Include the first of the 15 lookback days.
    start = begin - dt.timedelta(days=16)
    end = dt.date.fromisoformat(spec["run_date"]) + dt.timedelta(days=1)
    dates = f"after:{start} before:{end}"
    queries = [f'{dates} label:{quoted(profile["label"])} has:attachment {exclusions}']
    senders = " ".join("-from:" + s for s in profile.get("exclude_senders", []))
    if profile.get("tax_id"):
        queries.append(f'{dates} has:attachment {exclusions} {quoted(profile["tax_id"])} {senders}'.rstrip())
    if profile.get("broad_pdf_sweep"):
        queries.append(f'{dates} {{filename:pdf számla szamla invoice jóváírás jovairas "credit note"}} {exclusions}')
    return queries
