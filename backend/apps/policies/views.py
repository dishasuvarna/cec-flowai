from rest_framework.response import Response
from rest_framework.views import APIView
from .retriever import search


class PolicySearchView(APIView):
    def get(self, request):
        q = request.query_params.get("q", "")
        return Response({"query": q, "results": search(q) if q else []})
