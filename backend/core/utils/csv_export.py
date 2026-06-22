import csv
from io import StringIO

from django.http import HttpResponse


def is_csv_export(request):
    return (request.query_params.get("export") or "").strip().lower() == "csv"


def csv_response(*, filename, headers, rows):
    buffer = StringIO()
    writer = csv.writer(buffer)
    writer.writerow(headers)
    for row in rows:
        writer.writerow(row)
    response = HttpResponse(buffer.getvalue(), content_type="text/csv")
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    return response
