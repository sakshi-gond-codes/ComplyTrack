from urllib.parse import urlencode


def querystring_without_page(request):
    query = request.GET.copy()
    query.pop("page", None)
    return urlencode(query, doseq=True)
