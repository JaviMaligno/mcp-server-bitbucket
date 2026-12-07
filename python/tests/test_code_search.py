import asyncio
import json

from src.bitbucket_client import BitbucketClient
from src.server import mcp


def call_search(args):
    content = asyncio.run(mcp.call_tool("search_code", args))
    return json.loads(content[0].text)


def test_code_search_uses_workspace_endpoint_and_resumes(monkeypatch, mock_bitbucket_api):
    with BitbucketClient() as client:
        monkeypatch.setattr("src.server.get_client", lambda: client)
        route = mock_bitbucket_api.post("/workspaces/test-workspace/codesearch").respond(200, json={
            "id": "page-1",
            "pagination": {"has_more": True, "next_cursor": "next-page"},
            "metadata": {"total_count": 2},
            "matched_files": [{
                "path": "src/main.py",
                "version": "a" * 40,
                "matched_chunks": [{"source_code": "print(value)", "matched_line_numbers": [7]}],
                "unstable_field": "ignored",
            }],
        })
        args = {"search_term": '"print(value)"', "path": "src/*.py", "language": "python", "limit": 1}

        first = call_search(args)
        assert first["matched_files"] == [{
            "path": "src/main.py",
            "version": "a" * 40,
            "matched_chunks": [{"source_code": "print(value)", "matched_line_numbers": [7]}],
        }]
        assert first["has_more"] is True
        assert first["total_count"] == 2
        payload = {
            "query": {"search_term": args["search_term"], "filters": {"and": [
                {"attribute": "path", "wildcard": "src/*.py"},
                {"attribute": "language", "eq": "python"},
            ]}},
            "config": {"max_results": 1},
        }
        assert json.loads(route.calls.last.request.content) == payload

        route.respond(200, json={
            "id": "page-2", "pagination": {"has_more": False}, "metadata": {"total_count": 0},
        })
        second = call_search({
            **args, "request_id": first["request_id"], "cursor": first["next_cursor"],
        })
        assert second == {
            "repositories": [], "matched_files": [], "request_id": "page-2",
            "has_more": False, "next_cursor": None,
        }
        assert json.loads(route.calls.last.request.content) == {
            **payload, "request_id": "page-1", "pagination": {"next_cursor": "next-page"},
        }

        invalid = call_search({**args, "cursor": "next-page"})
        assert "must be supplied together" in invalid["error"]
        assert route.call_count == 2
