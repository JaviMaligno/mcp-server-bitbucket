"""Bitbucket MCP Server using FastMCP.

Provides tools for interacting with Bitbucket repositories,
pull requests, pipelines, branches, commits, deployments, and webhooks.

Usage:
    # Run as stdio server (for Claude Desktop/Code)
    python -m src.server

    # Or via poetry script
    bitbucket-mcp

Output format configuration:
    Set OUTPUT_FORMAT=toon for ~30-40% token savings (TOON format)
    Default is JSON for maximum compatibility
"""
from typing import Annotated, Optional

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
from pydantic import Field

from src.bitbucket_client import get_client
from src.formatter import formatted
from src.settings import CommitStatusState, MergeStrategy, PRState
from src.models import (
    BranchRestriction,
    BranchSummary,
    CommentSummary,
    CommitDetail,
    CommitStatus,
    CommitSummary,
    DeploymentSummary,
    DirectoryEntry,
    EnvironmentSummary,
    GroupPermission,
    PipelineDetail,
    PipelineStep,
    PipelineSummary,
    PipelineVariableSummary,
    ProjectDetail,
    ProjectSummary,
    PullRequestDetail,
    PullRequestSummary,
    RepositoryDetail,
    RepositorySummary,
    TagSummary,
    UserPermission,
    WebhookSummary,
)
from src.utils import (
    handle_bitbucket_error,
    not_found_response,
    sanitize_search_term,
    truncate_hash,
)
from src.__version__ import __version__

# Initialize FastMCP server with version in instructions
mcp = FastMCP(
    "bitbucket",
    instructions=f"Bitbucket MCP Server v{__version__} - Tools for Bitbucket API operations",
)


# ==================== VALIDATION HELPERS ====================


def validate_limit(limit: int, max_limit: int = 100) -> int:
    """Validate and clamp limit parameter.

    Args:
        limit: Requested limit
        max_limit: Maximum allowed limit

    Returns:
        Validated limit between 1 and max_limit
    """
    if limit < 1:
        return 1
    if limit > max_limit:
        return max_limit
    return limit


# ==================== REPOSITORY TOOLS ====================


@mcp.tool()
@handle_bitbucket_error
@formatted
def get_repository(repo_slug: str) -> dict:
    """Get information about a Bitbucket repository.

    Args:
        repo_slug: Repository slug (e.g., "anzsic_classifier")

    Returns:
        Repository info including name, description, clone URLs, and metadata
    """
    client = get_client()
    result = client.get_repository(repo_slug)
    if not result:
        return not_found_response("Repository", repo_slug)

    return RepositoryDetail.from_api(result, client.extract_clone_urls(result)).model_dump()


@mcp.tool()
@handle_bitbucket_error
@formatted
def create_repository(
    repo_slug: str,
    project_key: Optional[str] = None,
    is_private: bool = True,
    description: str = "",
) -> dict:
    """Create a new Bitbucket repository.

    Args:
        repo_slug: Repository slug (lowercase, no spaces)
        project_key: Project key to create repo under (optional)
        is_private: Whether repository is private (default: True)
        description: Repository description

    Returns:
        Created repository info with clone URLs
    """
    client = get_client()
    result = client.create_repository(
        repo_slug=repo_slug,
        project_key=project_key,
        is_private=is_private,
        description=description,
    )
    return {
        "name": result.get("name"),
        "full_name": result.get("full_name"),
        "clone_urls": client.extract_clone_urls(result),
    }


@mcp.tool()
@handle_bitbucket_error
@formatted
def delete_repository(repo_slug: str) -> dict:
    """Delete a Bitbucket repository.

    WARNING: This action is irreversible!

    Args:
        repo_slug: Repository slug to delete

    Returns:
        Success status
    """
    client = get_client()
    client.delete_repository(repo_slug)
    return {}


@mcp.tool()
@handle_bitbucket_error
@formatted
def list_repositories(
    project_key: Optional[str] = None,
    search: Optional[str] = None,
    query: Optional[str] = None,
    limit: int = 50,
) -> dict:
    """List and search repositories in the workspace.

    Args:
        project_key: Filter by project key (optional)
        search: Simple search term for repository name (optional)
                Uses fuzzy matching: search="anzsic" finds "anzsic_classifier"
        query: Advanced Bitbucket query syntax (optional)
               Examples:
               - name ~ "api" (partial name match)
               - description ~ "classifier" (search description)
               - is_private = false (public repos only)
               - name ~ "test" AND is_private = true
        limit: Maximum number of results (default: 50, max: 100)

    Returns:
        List of repositories with basic info
    """
    client = get_client()

    # Convert simple search to query syntax
    # Sanitize search term to prevent BQL injection
    effective_query = query
    if search and not query:
        safe_search = sanitize_search_term(search)
        effective_query = f'name ~ "{safe_search}"'

    validated_limit = validate_limit(limit)

    repos = client.list_repositories(
        project_key=project_key,
        query=effective_query,
        limit=validated_limit,
    )
    return {
        "repositories": [RepositorySummary.from_api(r).model_dump() for r in repos],
    }


# ==================== PULL REQUEST TOOLS ====================


@mcp.tool()
@handle_bitbucket_error
@formatted
def create_pull_request(
    repo_slug: str,
    title: str,
    source_branch: str,
    destination_branch: str = "main",
    description: str = "",
    close_source_branch: bool = True,
) -> dict:
    """Create a pull request in a Bitbucket repository.

    Args:
        repo_slug: Repository slug (e.g., "anzsic_classifier")
        title: PR title
        source_branch: Source branch name
        destination_branch: Target branch (default: main)
        description: PR description in markdown
        close_source_branch: Delete source branch after merge (default: True)

    Returns:
        Created PR info with id, url, and state
    """
    client = get_client()
    result = client.create_pull_request(
        repo_slug=repo_slug,
        title=title,
        source_branch=source_branch,
        destination_branch=destination_branch,
        description=description,
        close_source_branch=close_source_branch,
    )
    return {
        "id": result.get("id"),
        "title": result.get("title"),
        "state": result.get("state"),
        "url": client.extract_pr_url(result),
    }


@mcp.tool()
@handle_bitbucket_error
@formatted
def get_pull_request(repo_slug: str, pr_id: int) -> dict:
    """Get information about a pull request.

    Args:
        repo_slug: Repository slug
        pr_id: Pull request ID

    Returns:
        PR info including state, author, reviewers, and merge status
    """
    client = get_client()
    result = client.get_pull_request(repo_slug, pr_id)
    if not result:
        return not_found_response("PR", f"#{pr_id}")

    return PullRequestDetail.from_api(result, client.extract_pr_url(result)).model_dump()


@mcp.tool()
@handle_bitbucket_error
@formatted
def list_pull_requests(
    repo_slug: str,
    state: str = "OPEN",
    limit: int = 20,
) -> dict:
    """List pull requests in a repository.

    Args:
        repo_slug: Repository slug
        state: Filter by state: OPEN, MERGED, DECLINED, SUPERSEDED (default: OPEN)
        limit: Maximum number of results (default: 20, max: 100)

    Returns:
        List of PRs with basic info
    """
    # Validate state - use enum value or default to OPEN
    try:
        validated_state = PRState(state.upper()).value
    except ValueError:
        validated_state = PRState.OPEN.value

    client = get_client()
    prs = client.list_pull_requests(repo_slug, state=validated_state, limit=validate_limit(limit))
    return {
        "pull_requests": [
            PullRequestSummary.from_api(pr, client.extract_pr_url(pr)).model_dump()
            for pr in prs
        ],
    }


@mcp.tool()
@handle_bitbucket_error
@formatted
def merge_pull_request(
    repo_slug: str,
    pr_id: int,
    merge_strategy: str = "merge_commit",
    close_source_branch: bool = True,
    message: Optional[str] = None,
) -> dict:
    """Merge a pull request.

    Args:
        repo_slug: Repository slug
        pr_id: Pull request ID
        merge_strategy: One of 'merge_commit', 'squash', 'fast_forward' (default: merge_commit)
        close_source_branch: Delete source branch after merge (default: True)
        message: Optional merge commit message

    Returns:
        Merged PR info
    """
    # Validate merge strategy - use enum value or default to merge_commit
    try:
        validated_strategy = MergeStrategy(merge_strategy.lower()).value
    except ValueError:
        validated_strategy = MergeStrategy.MERGE_COMMIT.value

    client = get_client()
    result = client.merge_pull_request(
        repo_slug=repo_slug,
        pr_id=pr_id,
        merge_strategy=validated_strategy,
        close_source_branch=close_source_branch,
        message=message,
    )
    return {
        "id": result.get("id"),
        "state": result.get("state"),
        "merge_commit": result.get("merge_commit", {}).get("hash"),
        "url": client.extract_pr_url(result),
    }


# ==================== PIPELINE TOOLS ====================


@mcp.tool()
@handle_bitbucket_error
@formatted
def trigger_pipeline(
    repo_slug: str,
    branch: Optional[str] = None,
    commit: Optional[str] = None,
    custom_pipeline: Optional[str] = None,
    variables: Optional[list] = None,
) -> dict:
    """Trigger a pipeline run on a repository.

    Supports custom pipelines (from 'custom:' section in bitbucket-pipelines.yml)
    and commit-based triggers.

    Args:
        repo_slug: Repository slug
        branch: Branch to run pipeline on (default: main). Mutually exclusive with commit.
        commit: Commit hash to run pipeline on. Mutually exclusive with branch.
        custom_pipeline: Name of custom pipeline from 'custom:' section
                        (e.g., "deploy-staging", "dry-run")
        variables: Pipeline variables as list of {key, value, secured?} objects.
                  Example: [{"key": "ENV", "value": "prod", "secured": false}]

    Returns:
        Pipeline run info with uuid and state

    Examples:
        # Default branch pipeline
        trigger_pipeline(repo_slug="my-repo")

        # Custom pipeline
        trigger_pipeline(repo_slug="my-repo", custom_pipeline="deploy-staging")

        # Custom pipeline on specific commit
        trigger_pipeline(repo_slug="my-repo", commit="abc123", custom_pipeline="dry-run")

        # With secured variables
        trigger_pipeline(repo_slug="my-repo", variables=[
            {"key": "ENV", "value": "prod"},
            {"key": "SECRET", "value": "xxx", "secured": true}
        ])
    """
    client = get_client()
    result = client.trigger_pipeline(
        repo_slug=repo_slug,
        branch=branch,
        commit=commit,
        custom_pipeline=custom_pipeline,
        variables=variables,
    )
    return {
        "uuid": result.get("uuid"),
        "build_number": result.get("build_number"),
        "state": result.get("state", {}).get("name"),
    }


@mcp.tool()
@handle_bitbucket_error
@formatted
def get_pipeline(repo_slug: str, pipeline_uuid: str) -> dict:
    """Get status of a pipeline run.

    Args:
        repo_slug: Repository slug
        pipeline_uuid: Pipeline UUID (from trigger_pipeline) or build number (e.g. "2256")

    Returns:
        Pipeline status including state, duration, and steps
    """
    client = get_client()
    result = client.get_pipeline(repo_slug, pipeline_uuid)
    if not result:
        return not_found_response("Pipeline", pipeline_uuid)

    return PipelineDetail.from_api(result).model_dump()


@mcp.tool()
@handle_bitbucket_error
@formatted
def list_pipelines(repo_slug: str, limit: int = 10) -> dict:
    """List recent pipeline runs for a repository.

    Args:
        repo_slug: Repository slug
        limit: Maximum number of results (default: 10)

    Returns:
        List of recent pipeline runs
    """
    client = get_client()
    pipelines = client.list_pipelines(repo_slug, limit=validate_limit(limit))
    return {
        "pipelines": [PipelineSummary.from_api(p).model_dump() for p in pipelines],
    }


@mcp.tool()
@handle_bitbucket_error
@formatted
def get_pipeline_logs(
    repo_slug: str,
    pipeline_uuid: str,
    step_uuid: Optional[str] = None,
) -> dict:
    """Get logs for a pipeline run.

    If step_uuid is not provided, returns list of steps to choose from.

    Args:
        repo_slug: Repository slug
        pipeline_uuid: Pipeline UUID or build number (e.g. "2256")
        step_uuid: Step UUID (optional, get from steps list first)

    Returns:
        Pipeline logs or list of available steps
    """
    client = get_client()

    if not step_uuid:
        # Return list of steps
        steps = client.get_pipeline_steps(repo_slug, pipeline_uuid)
        return {
            "message": "Provide step_uuid to get logs for a specific step",
            "steps": [PipelineStep.from_api(s).model_dump() for s in steps],
        }

    # Get logs for specific step
    logs = client.get_pipeline_logs(repo_slug, pipeline_uuid, step_uuid)
    return {
        "step_uuid": step_uuid,
        "logs": logs if logs else "(no logs available)",
    }


@mcp.tool()
@handle_bitbucket_error
@formatted
def stop_pipeline(repo_slug: str, pipeline_uuid: str) -> dict:
    """Stop a running pipeline.

    Args:
        repo_slug: Repository slug
        pipeline_uuid: Pipeline UUID or build number (e.g. "2256")

    Returns:
        Updated pipeline status
    """
    client = get_client()
    result = client.stop_pipeline(repo_slug, pipeline_uuid)
    return {
        "uuid": result.get("uuid"),
        "state": result.get("state", {}).get("name"),
    }


# ==================== PIPELINE VARIABLE TOOLS ====================


@mcp.tool()
@handle_bitbucket_error
@formatted
def list_pipeline_variables(repo_slug: str, limit: int = 50) -> dict:
    """List pipeline variables for a repository.

    Args:
        repo_slug: Repository slug
        limit: Maximum number of results (default: 50)

    Returns:
        List of pipeline variables with key, secured status, and value (if not secured)
    """
    client = get_client()
    variables = client.list_pipeline_variables(repo_slug, limit=validate_limit(limit))
    return {
        "variables": [
            PipelineVariableSummary.from_api(v).model_dump() for v in variables
        ],
    }


@mcp.tool()
@handle_bitbucket_error
@formatted
def get_pipeline_variable(repo_slug: str, variable_uuid: str) -> dict:
    """Get details about a specific pipeline variable.

    Args:
        repo_slug: Repository slug
        variable_uuid: Variable UUID (from list_pipeline_variables)

    Returns:
        Variable details including key, secured status, and value (if not secured)
    """
    client = get_client()
    result = client.get_pipeline_variable(repo_slug, variable_uuid)
    if not result:
        return not_found_response("Pipeline variable", variable_uuid)

    return PipelineVariableSummary.from_api(result).model_dump()


@mcp.tool()
@handle_bitbucket_error
@formatted
def create_pipeline_variable(
    repo_slug: str,
    key: str,
    value: str,
    secured: bool = False,
) -> dict:
    """Create a pipeline variable.

    Args:
        repo_slug: Repository slug
        key: Variable name (e.g., "PYPI_TOKEN", "AWS_SECRET_KEY")
        value: Variable value
        secured: Whether to encrypt the value (default: False).
                 Secured variables cannot be read back from the API.

    Returns:
        Created variable info with UUID
    """
    client = get_client()
    result = client.create_pipeline_variable(repo_slug, key, value, secured)
    return {
        "uuid": result.get("uuid"),
        "key": result.get("key"),
        "secured": result.get("secured"),
    }


@mcp.tool()
@handle_bitbucket_error
@formatted
def update_pipeline_variable(
    repo_slug: str,
    variable_uuid: str,
    value: str,
) -> dict:
    """Update a pipeline variable's value.

    Args:
        repo_slug: Repository slug
        variable_uuid: Variable UUID (from list_pipeline_variables)
        value: New variable value

    Returns:
        Updated variable info
    """
    client = get_client()
    result = client.update_pipeline_variable(repo_slug, variable_uuid, value)
    return {
        "uuid": result.get("uuid"),
        "key": result.get("key"),
        "secured": result.get("secured"),
    }


@mcp.tool()
@handle_bitbucket_error
@formatted
def delete_pipeline_variable(repo_slug: str, variable_uuid: str) -> dict:
    """Delete a pipeline variable.

    Args:
        repo_slug: Repository slug
        variable_uuid: Variable UUID (from list_pipeline_variables)

    Returns:
        Confirmation of deletion
    """
    client = get_client()
    client.delete_pipeline_variable(repo_slug, variable_uuid)
    return {}


# ==================== PROJECT TOOLS ====================


@mcp.tool()
@handle_bitbucket_error
@formatted
def list_projects(limit: int = 50) -> dict:
    """List projects in the workspace.

    Args:
        limit: Maximum number of results (default: 50)

    Returns:
        List of projects with key, name, and description
    """
    client = get_client()
    projects = client.list_projects(limit=validate_limit(limit))
    return {
        "projects": [ProjectSummary.from_api(p).model_dump() for p in projects],
    }


@mcp.tool()
@handle_bitbucket_error
@formatted
def get_project(project_key: str) -> dict:
    """Get information about a specific project.

    Args:
        project_key: Project key (e.g., "DS", "PROJ")

    Returns:
        Project info including name, description, and metadata
    """
    client = get_client()
    result = client.get_project(project_key)
    if not result:
        return not_found_response("Project", project_key)

    return ProjectDetail.from_api(result).model_dump()


# ==================== REPOSITORY UPDATE TOOLS ====================


@mcp.tool()
@handle_bitbucket_error
@formatted
def update_repository(
    repo_slug: str,
    project_key: Optional[str] = None,
    is_private: Optional[bool] = None,
    description: Optional[str] = None,
    name: Optional[str] = None,
) -> dict:
    """Update repository settings (project, visibility, description, name).

    Use this to move a repository to a different project, change visibility,
    update description, or rename the repository.

    Args:
        repo_slug: Repository slug (e.g., "anzsic_classifier")
        project_key: Move to different project (optional, e.g., "DS")
        is_private: Change visibility (optional)
        description: Update description (optional)
        name: Rename repository (optional)

    Returns:
        Updated repository info
    """
    client = get_client()
    result = client.update_repository(
        repo_slug=repo_slug,
        project_key=project_key,
        is_private=is_private,
        description=description,
        name=name,
    )
    return {
        "name": result.get("name"),
        "full_name": result.get("full_name"),
        "project": result.get("project", {}).get("key"),
        "private": result.get("is_private"),
        "description": result.get("description", ""),
    }


# ==================== BRANCH TOOLS ====================


@mcp.tool()
@handle_bitbucket_error
@formatted
def list_branches(repo_slug: str, limit: int = 50) -> dict:
    """List branches in a repository.

    Args:
        repo_slug: Repository slug
        limit: Maximum number of results (default: 50)

    Returns:
        List of branches with commit info
    """
    client = get_client()
    branches = client.list_branches(repo_slug, limit=validate_limit(limit))
    return {
        "branches": [BranchSummary.from_api(b).model_dump() for b in branches],
    }


@mcp.tool()
@handle_bitbucket_error
@formatted
def get_branch(repo_slug: str, branch_name: str) -> dict:
    """Get information about a specific branch.

    Args:
        repo_slug: Repository slug
        branch_name: Branch name

    Returns:
        Branch info with latest commit details
    """
    client = get_client()
    result = client.get_branch(repo_slug, branch_name)
    if not result:
        return not_found_response("Branch", branch_name)

    target = result.get("target", {})
    return {
        "name": result.get("name"),
        "latest_commit": {
            "hash": target.get("hash"),
            "message": target.get("message", ""),
            "author": (target.get("author") or {}).get("raw"),
            "date": target.get("date"),
        },
    }


# ==================== COMMIT TOOLS ====================


@mcp.tool()
@handle_bitbucket_error
@formatted
def list_commits(
    repo_slug: str, branch: Optional[str] = None, path: Optional[str] = None,
    limit: int = 20, include: Optional[list[str]] = None,
    exclude: Optional[list[str]] = None, cursor: Optional[str] = None,
) -> dict:
    """List a page of commits, newest first, without cloning.

    include selects commits reachable from any supplied branch/tag/hash; exclude
    removes commits reachable from those revisions. For commits in v2 but not v1,
    use include=["v2"], exclude=["v1"]. branch is an additional include alias.
    path restricts changes to a file/directory. Follow next_cursor until has_more
    is false. cursor preserves its issued filters/page size; limit (1-100) and
    filters apply only to the first page. Absence from one page is not absence
    from repository history.
    """
    page = get_client().list_commits_page(
        repo_slug, branch=branch, path=path, limit=validate_limit(limit),
        include=include, exclude=exclude, cursor=cursor,
    )
    return {"commits": [CommitSummary.from_api(c).model_dump() for c in page["values"]],
            "has_more": page["has_more"], "next_cursor": page["next_cursor"]}


@mcp.tool()
@handle_bitbucket_error
@formatted
def get_commit(repo_slug: str, commit: str) -> dict:
    """Get detailed information about a specific commit.

    Args:
        repo_slug: Repository slug
        commit: Commit hash (full or short)

    Returns:
        Commit details including message, author, date, and parents
    """
    client = get_client()
    result = client.get_commit(repo_slug, commit)
    if not result:
        return not_found_response("Commit", commit)

    return CommitDetail.from_api(result).model_dump()


@mcp.tool()
@handle_bitbucket_error
@formatted
def compare_commits(
    repo_slug: str, base: str, head: str, path: Optional[str] = None,
    limit: int = 50, cursor: Optional[str] = None,
) -> dict:
    """List changed files from base to head (git diff base head semantics).

    Revisions can be branches, tags or hashes. Returns a complete page of file
    statistics. Follow next_cursor for remaining files; cursor keeps its issued
    filters and page size. Use get_commit_diff for actual changed lines.
    """
    page = get_client().compare_commits_page(
        repo_slug, base, head, path=path, limit=validate_limit(limit), cursor=cursor,
    )
    return {
        "files": [{"path": (f.get("new") or {}).get("path") or (f.get("old") or {}).get("path"),
                   "status": f.get("status"), "+": f.get("lines_added", 0),
                   "-": f.get("lines_removed", 0)} for f in page["values"]],
        "has_more": page["has_more"], "next_cursor": page["next_cursor"],
    }


@mcp.tool()
@handle_bitbucket_error
@formatted
def get_commit_diff(
    repo_slug: str, base: str, head: str, path: Optional[str] = None,
    offset: int = 0, max_chars: int = 20000,
) -> dict:
    """Read the raw diff from base to head, optionally restricted to a file.

    Follows git diff base head semantics. A large response is clipped explicitly;
    pass next_offset to read the next chunk with the same revisions/path. Pin
    revisions to hashes when chunking so moving branches cannot change the diff.
    max_chars is clamped to 1-100000. Bitbucket may reject oversized diffs (555);
    narrow with path in that case. Binary differences may have no text patch.
    """
    diff = get_client().get_commit_diff(repo_slug, base, head, path=path)
    if diff is None:
        return {"error": "Diff or revision not found"}
    offset = max(0, offset)
    end = offset + validate_limit(max_chars, 100000)
    truncated = end < len(diff)
    return {"diff": diff[offset:end], "offset": offset, "total_chars": len(diff),
            "truncated": truncated, "next_offset": end if truncated else None}


@mcp.tool()
@handle_bitbucket_error
@formatted
def get_merge_base(repo_slug: str, base: str, head: str) -> dict:
    """Get Bitbucket's best common ancestor of two branches, tags or hashes.

    Useful for ancestry checks: compare the returned hash with a resolved commit.
    Bitbucket returns one best ancestor, even if the graph has several.
    """
    result = get_client().get_merge_base(repo_slug, base, head)
    return CommitDetail.from_api(result).model_dump() if result else {"error": "Common ancestor not found"}


@mcp.tool()
@handle_bitbucket_error
@formatted
def get_file_history(
    repo_slug: str, path: str, ref: str = "main", limit: int = 20,
    cursor: Optional[str] = None,
) -> dict:
    """List a file's history at a branch, tag or commit without cloning.

    Returns paths and full commit hashes, preserving paths reported by Bitbucket
    across renames. Use get_commit for author, message and date; Bitbucket omits
    those from filehistory. Follow next_cursor until has_more is false.
    cursor keeps its issued page size; limit only applies to the first page.
    """
    page = get_client().get_file_history(repo_slug, path, ref, validate_limit(limit), cursor)
    return {"history": [{"path": f.get("path"),
                         "commit": {"hash": (f.get("commit") or {}).get("hash", "")}}
                        for f in page["values"]],
            "has_more": page["has_more"], "next_cursor": page["next_cursor"]}


# ==================== COMMIT STATUS TOOLS ====================


@mcp.tool()
@handle_bitbucket_error
@formatted
def get_commit_statuses(
    repo_slug: str,
    commit: str,
    limit: int = 20,
) -> dict:
    """Get build/CI statuses for a commit.

    Args:
        repo_slug: Repository slug
        commit: Commit hash
        limit: Maximum number of results (default: 20)

    Returns:
        List of CI/CD statuses (builds, checks) for the commit
    """
    client = get_client()
    statuses = client.get_commit_statuses(repo_slug, commit, limit=validate_limit(limit))
    return {
        "commit": truncate_hash(commit),
        "statuses": [CommitStatus.from_api(s).model_dump() for s in statuses],
    }


@mcp.tool()
@handle_bitbucket_error
@formatted
def create_commit_status(
    repo_slug: str,
    commit: str,
    state: str,
    key: str,
    url: Optional[str] = None,
    name: Optional[str] = None,
    description: Optional[str] = None,
) -> dict:
    """Create a build status for a commit.

    Use this to report CI/CD status from external systems.

    Args:
        repo_slug: Repository slug
        commit: Commit hash
        state: Status state - one of: SUCCESSFUL, FAILED, INPROGRESS, STOPPED
        key: Unique identifier for this status (e.g., "my-ci-system")
        url: URL to the build details (optional)
        name: Display name for the status (optional)
        description: Status description (optional)

    Returns:
        Created status info
    """
    # Validate state - must be a valid CommitStatusState
    try:
        validated_state = CommitStatusState(state.upper()).value
    except ValueError:
        return {"success": False, "error": f"Invalid state '{state}'. Must be one of: SUCCESSFUL, FAILED, INPROGRESS, STOPPED"}

    client = get_client()
    result = client.create_commit_status(
        repo_slug=repo_slug,
        commit=commit,
        state=validated_state,
        key=key,
        url=url,
        name=name,
        description=description,
    )
    return {
        "key": result.get("key"),
        "state": result.get("state"),
        "name": result.get("name"),
        "url": result.get("url"),
    }


# ==================== PR COMMENT & REVIEW TOOLS ====================


@mcp.tool()
@handle_bitbucket_error
@formatted
def list_pr_comments(
    repo_slug: str,
    pr_id: int,
    limit: int = 50,
) -> dict:
    """List comments on a pull request.

    Args:
        repo_slug: Repository slug
        pr_id: Pull request ID
        limit: Maximum number of results (default: 50)

    Returns:
        List of comments with author, content, and timestamps
    """
    client = get_client()
    comments = client.list_pr_comments(repo_slug, pr_id, limit=validate_limit(limit))
    return {
        "pr_id": pr_id,
        "comments": [CommentSummary.from_api(c).model_dump() for c in comments],
    }


@mcp.tool()
@handle_bitbucket_error
@formatted
def add_pr_comment(
    repo_slug: str,
    pr_id: int,
    content: str,
    file_path: Optional[str] = None,
    line: Optional[int] = None,
) -> dict:
    """Add a comment to a pull request.

    Can add general comments or inline comments on specific lines.

    Args:
        repo_slug: Repository slug
        pr_id: Pull request ID
        content: Comment content (markdown supported)
        file_path: File path for inline comment (optional)
        line: Line number for inline comment (optional, requires file_path)

    Returns:
        Created comment info
    """
    client = get_client()
    inline = None
    if file_path and line:
        inline = {"path": file_path, "to": line}

    result = client.add_pr_comment(
        repo_slug=repo_slug,
        pr_id=pr_id,
        content=content,
        inline=inline,
    )
    return {
        "id": result.get("id"),
        "content": result.get("content", {}).get("raw", ""),
        "inline": inline,
    }


@mcp.tool()
@handle_bitbucket_error
@formatted
def approve_pr(repo_slug: str, pr_id: int) -> dict:
    """Approve a pull request.

    Args:
        repo_slug: Repository slug
        pr_id: Pull request ID

    Returns:
        Approval confirmation
    """
    client = get_client()
    result = client.approve_pr(repo_slug, pr_id)
    return {
        "pr_id": pr_id,
        "approved_by": result.get("user", {}).get("display_name"),
    }


@mcp.tool()
@handle_bitbucket_error
@formatted
def unapprove_pr(repo_slug: str, pr_id: int) -> dict:
    """Remove your approval from a pull request.

    Args:
        repo_slug: Repository slug
        pr_id: Pull request ID

    Returns:
        Confirmation of approval removal
    """
    client = get_client()
    client.unapprove_pr(repo_slug, pr_id)
    return {"pr_id": pr_id}


@mcp.tool()
@handle_bitbucket_error
@formatted
def request_changes_pr(repo_slug: str, pr_id: int) -> dict:
    """Request changes on a pull request.

    Args:
        repo_slug: Repository slug
        pr_id: Pull request ID

    Returns:
        Confirmation of change request
    """
    client = get_client()
    result = client.request_changes_pr(repo_slug, pr_id)
    return {
        "pr_id": pr_id,
        "requested_by": result.get("user", {}).get("display_name"),
    }


@mcp.tool()
@handle_bitbucket_error
@formatted
def decline_pr(repo_slug: str, pr_id: int) -> dict:
    """Decline (close without merging) a pull request.

    Args:
        repo_slug: Repository slug
        pr_id: Pull request ID

    Returns:
        Declined PR info
    """
    client = get_client()
    result = client.decline_pr(repo_slug, pr_id)
    return {
        "pr_id": pr_id,
        "state": result.get("state"),
    }


@mcp.tool()
@handle_bitbucket_error
@formatted
def get_pr_diff(repo_slug: str, pr_id: int) -> dict:
    """Get the diff of a pull request.

    Args:
        repo_slug: Repository slug
        pr_id: Pull request ID

    Returns:
        Diff content as text
    """
    client = get_client()
    diff = client.get_pr_diff(repo_slug, pr_id)
    if not diff:
        return {"error": f"PR #{pr_id} not found or has no diff"}

    # Truncate if too long
    max_length = 50000
    truncated = len(diff) > max_length
    return {
        "pr_id": pr_id,
        "diff": diff[:max_length] if truncated else diff,
        "truncated": truncated,
        "total_length": len(diff),
    }


# ==================== DEPLOYMENT TOOLS ====================


@mcp.tool()
@handle_bitbucket_error
@formatted
def list_environments(repo_slug: str, limit: int = 20) -> dict:
    """List deployment environments for a repository.

    Args:
        repo_slug: Repository slug
        limit: Maximum number of results (default: 20)

    Returns:
        List of environments (e.g., test, staging, production)
    """
    client = get_client()
    environments = client.list_environments(repo_slug, limit=validate_limit(limit))
    return {
        "environments": [EnvironmentSummary.from_api(e).model_dump() for e in environments],
    }


@mcp.tool()
@handle_bitbucket_error
@formatted
def get_environment(repo_slug: str, environment_uuid: str) -> dict:
    """Get details about a specific deployment environment.

    Args:
        repo_slug: Repository slug
        environment_uuid: Environment UUID (from list_environments)

    Returns:
        Environment details including restrictions and variables
    """
    client = get_client()
    result = client.get_environment(repo_slug, environment_uuid)
    if not result:
        return not_found_response("Environment", environment_uuid)

    return {
        "uuid": result.get("uuid"),
        "name": result.get("name"),
        "environment_type": (result.get("environment_type") or {}).get("name"),
        "rank": result.get("rank"),
        "restrictions": result.get("restrictions"),
        "lock": result.get("lock"),
    }


@mcp.tool()
@handle_bitbucket_error
@formatted
def list_deployment_history(
    repo_slug: str,
    environment_uuid: str,
    limit: int = 20,
) -> dict:
    """Get deployment history for a specific environment.

    Args:
        repo_slug: Repository slug
        environment_uuid: Environment UUID (from list_environments)
        limit: Maximum number of results (default: 20)

    Returns:
        List of deployments with status, commit, and timestamps
    """
    client = get_client()
    deployments = client.list_deployment_history(
        repo_slug, environment_uuid, limit=validate_limit(limit)
    )
    return {
        "deployments": [DeploymentSummary.from_api(d).model_dump() for d in deployments],
    }


# ==================== WEBHOOK TOOLS ====================


@mcp.tool()
@handle_bitbucket_error
@formatted
def list_webhooks(repo_slug: str, limit: int = 50) -> dict:
    """List webhooks configured for a repository.

    Args:
        repo_slug: Repository slug
        limit: Maximum number of results (default: 50)

    Returns:
        List of webhooks with URL, events, and status
    """
    client = get_client()
    webhooks = client.list_webhooks(repo_slug, limit=validate_limit(limit))
    return {
        "webhooks": [WebhookSummary.from_api(w).model_dump() for w in webhooks],
    }


@mcp.tool()
@handle_bitbucket_error
@formatted
def create_webhook(
    repo_slug: str,
    url: str,
    events: list,
    description: str = "",
    active: bool = True,
) -> dict:
    """Create a webhook for a repository.

    Args:
        repo_slug: Repository slug
        url: URL to call when events occur
        events: List of events to trigger on. Common events:
                - repo:push (code pushed)
                - pullrequest:created, pullrequest:updated, pullrequest:merged
                - pullrequest:approved, pullrequest:unapproved
                - pullrequest:comment_created
        description: Webhook description (optional)
        active: Whether webhook is active (default: True)

    Returns:
        Created webhook info with UUID
    """
    client = get_client()
    result = client.create_webhook(
        repo_slug=repo_slug,
        url=url,
        events=events,
        description=description,
        active=active,
    )
    return {
        "uuid": result.get("uuid"),
        "url": result.get("url"),
        "events": result.get("events"),
        "active": result.get("active"),
    }


@mcp.tool()
@handle_bitbucket_error
@formatted
def get_webhook(repo_slug: str, webhook_uuid: str) -> dict:
    """Get details about a specific webhook.

    Args:
        repo_slug: Repository slug
        webhook_uuid: Webhook UUID (from list_webhooks)

    Returns:
        Webhook details including URL, events, and status
    """
    client = get_client()
    result = client.get_webhook(repo_slug, webhook_uuid)
    if not result:
        return not_found_response("Webhook", webhook_uuid)

    return WebhookSummary.from_api(result).model_dump()


@mcp.tool()
@handle_bitbucket_error
@formatted
def delete_webhook(repo_slug: str, webhook_uuid: str) -> dict:
    """Delete a webhook.

    Args:
        repo_slug: Repository slug
        webhook_uuid: Webhook UUID (from list_webhooks)

    Returns:
        Confirmation of deletion
    """
    client = get_client()
    client.delete_webhook(repo_slug, webhook_uuid)
    return {}


# ==================== TAGS ====================


@mcp.tool()
@handle_bitbucket_error
@formatted
def list_tags(
    repo_slug: str, limit: int = 50, query: Optional[str] = None,
    sort: str = "-target.date", cursor: Optional[str] = None,
) -> dict:
    """List a page of tags with their target commits.

    query is Bitbucket's tag filter (e.g. name ~ "v2"). sort defaults to target
    commit date descending; use name/-name for natural version-name ordering.
    Target date is not tag creation date or proof of ancestry. Follow next_cursor
    until has_more is false. cursor retains its issued filters and page size.
    """
    page = get_client().list_tags_page(repo_slug, validate_limit(limit), query, sort, cursor)
    return {"tags": [TagSummary.from_api(t).model_dump() for t in page["values"]],
            "has_more": page["has_more"], "next_cursor": page["next_cursor"]}


@mcp.tool()
@handle_bitbucket_error
@formatted
def get_tag(repo_slug: str, tag_name: str) -> dict:
    """Resolve an exact tag name without scanning pages; returns full target hash."""
    tag = get_client().get_tag(repo_slug, tag_name)
    if not tag:
        return not_found_response("Tag", tag_name)
    result = TagSummary.from_api(tag).model_dump()
    result["target"] = (tag.get("target") or {}).get("hash", "")
    return result


@mcp.tool()
@handle_bitbucket_error
@formatted
def create_tag(
    repo_slug: str,
    name: str,
    target: str,
    message: str = "",
) -> dict:
    """Create a new tag in a repository.

    Args:
        repo_slug: Repository slug
        name: Tag name (e.g., "v1.0.0")
        target: Commit hash or branch name to tag
        message: Optional tag message (for annotated tags)

    Returns:
        Created tag info
    """
    client = get_client()
    result = client.create_tag(
        repo_slug,
        name=name,
        target=target,
        message=message if message else None,
    )
    return {
        "name": result.get("name"),
        "target": truncate_hash(result.get("target", {}).get("hash")),
        "message": result.get("message", ""),
    }


@mcp.tool()
@handle_bitbucket_error
@formatted
def delete_tag(repo_slug: str, tag_name: str) -> dict:
    """Delete a tag from a repository.

    Args:
        repo_slug: Repository slug
        tag_name: Tag name to delete

    Returns:
        Confirmation of deletion
    """
    client = get_client()
    client.delete_tag(repo_slug, tag_name)
    return {}


# ==================== BRANCH RESTRICTIONS ====================


@mcp.tool()
@handle_bitbucket_error
@formatted
def list_branch_restrictions(repo_slug: str, limit: int = 50) -> dict:
    """List branch restrictions (protection rules) in a repository.

    Args:
        repo_slug: Repository slug
        limit: Maximum number of results (default: 50)

    Returns:
        List of branch restrictions with kind, pattern, and settings
    """
    client = get_client()
    restrictions = client.list_branch_restrictions(repo_slug, limit=validate_limit(limit))
    return {
        "restrictions": [BranchRestriction.from_api(r).model_dump() for r in restrictions],
    }


@mcp.tool()
@handle_bitbucket_error
@formatted
def create_branch_restriction(
    repo_slug: str,
    kind: str,
    pattern: str = "",
    branch_match_kind: str = "glob",
    branch_type: str = "",
    value: int = 0,
) -> dict:
    """Create a branch restriction (protection rule).

    Args:
        repo_slug: Repository slug
        kind: Type of restriction. Common values:
              - "push" - Restrict who can push
              - "force" - Restrict force push
              - "delete" - Restrict branch deletion
              - "restrict_merges" - Restrict who can merge
              - "require_passing_builds_to_merge" - Require CI to pass
              - "require_approvals_to_merge" - Require PR approvals
              - "require_default_reviewer_approvals_to_merge"
              - "require_no_changes_requested"
              - "require_tasks_to_be_completed"
        pattern: Branch pattern (e.g., "main", "release/*"). Required for glob match.
        branch_match_kind: How to match branches - "glob" (pattern) or "branching_model" (development/production)
        branch_type: Branch type when using branching_model - "development", "production", or specific category
        value: Numeric value for restrictions that need it (e.g., number of required approvals)

    Returns:
        Created restriction info with ID
    """
    client = get_client()
    result = client.create_branch_restriction(
        repo_slug,
        kind=kind,
        pattern=pattern,
        branch_match_kind=branch_match_kind,
        branch_type=branch_type if branch_type else None,
        value=value if value else None,
    )
    return {
        "id": result.get("id"),
        "kind": result.get("kind"),
    }


@mcp.tool()
@handle_bitbucket_error
@formatted
def delete_branch_restriction(repo_slug: str, restriction_id: int) -> dict:
    """Delete a branch restriction.

    Args:
        repo_slug: Repository slug
        restriction_id: Restriction ID (from list_branch_restrictions)

    Returns:
        Confirmation of deletion
    """
    client = get_client()
    client.delete_branch_restriction(repo_slug, restriction_id)
    return {}


# ==================== SOURCE ====================


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=True))
@handle_bitbucket_error
@formatted
def search_code(
    search_term: Annotated[str, Field(max_length=1024, pattern=r"\S")],
    repo_slug: Optional[Annotated[str, Field(pattern=r"\S")]] = None,
    path: Optional[Annotated[str, Field(pattern=r"\S")]] = None,
    language: Optional[Annotated[str, Field(pattern=r"\S")]] = None,
    limit: Annotated[int, Field(strict=True, ge=1, le=100)] = 20,
    request_id: Optional[Annotated[str, Field(pattern=r"\S")]] = None,
    cursor: Optional[Annotated[str, Field(pattern=r"\S")]] = None,
) -> dict:
    """Search code across default branches in the configured Bitbucket workspace.

    Args:
        search_term: Non-blank text to search for in code.
        repo_slug: Exact repository slug.
        path: File path or glob such as src/*.py, matched against the full repository-relative path.
        language: Bitbucket language name, such as python.
        limit: Maximum results per page (1–100, default 20).
        request_id: Previous page request_id, required with cursor.
        cursor: Previous page next_cursor, required with request_id.

    Returns:
        Matching files and line snippets. For another page, pass request_id and
        next_cursor as cursor, with the same search term and filters.
    """
    return get_client().search_code(
        search_term, repo_slug=repo_slug, path=path, language=language,
        limit=limit, request_id=request_id, cursor=cursor,
    )


@mcp.tool()
@handle_bitbucket_error
@formatted
def get_file_content(
    repo_slug: str,
    path: str,
    ref: str = "main",
) -> dict:
    """Get the content of a file from a repository.

    Read file contents without cloning the repository.

    Args:
        repo_slug: Repository slug
        path: File path (e.g., "src/main.py", "README.md")
        ref: Branch, tag, or commit hash (default: "main")

    Returns:
        File content as text (or error if binary/not found)
    """
    client = get_client()
    content = client.get_file_content(repo_slug, path, ref=ref)
    if content is None:
        return {"error": f"File '{path}' not found at ref '{ref}'"}

    return {
        "path": path,
        "ref": ref,
        "content": content,
        "size": len(content),
    }


@mcp.tool()
@handle_bitbucket_error
@formatted
def list_directory(
    repo_slug: str,
    path: str = "",
    ref: str = "main",
    limit: int = 100,
) -> dict:
    """List contents of a directory in a repository.

    Browse repository structure without cloning.

    Args:
        repo_slug: Repository slug
        path: Directory path (empty string for root)
        ref: Branch, tag, or commit hash (default: "main")
        limit: Maximum number of entries (default: 100)

    Returns:
        List of files and directories with their types and sizes
    """
    client = get_client()
    entries = client.list_directory(repo_slug, path, ref=ref, limit=validate_limit(limit))

    return {
        "path": path or "/",
        "ref": ref,
        "entries": [DirectoryEntry.from_api(e).model_dump() for e in entries],
    }


# ==================== REPOSITORY PERMISSIONS - USERS ====================


@mcp.tool()
@handle_bitbucket_error
@formatted
def list_user_permissions(repo_slug: str, limit: int = 50) -> dict:
    """List user permissions for a repository.

    Args:
        repo_slug: Repository slug
        limit: Maximum number of results (default: 50)

    Returns:
        List of users with their permission levels
    """
    client = get_client()
    permissions = client.list_user_permissions(repo_slug, limit=validate_limit(limit))
    return {
        "users": [UserPermission.from_api(p).model_dump() for p in permissions],
    }


@mcp.tool()
@handle_bitbucket_error
@formatted
def get_user_permission(repo_slug: str, selected_user: str) -> dict:
    """Get a specific user's permission for a repository.

    Args:
        repo_slug: Repository slug
        selected_user: User's account_id or UUID

    Returns:
        User's permission level
    """
    client = get_client()
    result = client.get_user_permission(repo_slug, selected_user)
    if not result:
        return not_found_response("User permission", selected_user)

    return UserPermission.from_api(result).model_dump()


@mcp.tool()
@handle_bitbucket_error
@formatted
def update_user_permission(
    repo_slug: str,
    selected_user: str,
    permission: str,
) -> dict:
    """Update or add a user's permission for a repository.

    Args:
        repo_slug: Repository slug
        selected_user: User's account_id or UUID
        permission: Permission level - "read", "write", or "admin"

    Returns:
        Updated permission info
    """
    client = get_client()
    result = client.update_user_permission(repo_slug, selected_user, permission)
    return {
        "user": result.get("user", {}).get("display_name"),
        "permission": result.get("permission"),
    }


@mcp.tool()
@handle_bitbucket_error
@formatted
def delete_user_permission(repo_slug: str, selected_user: str) -> dict:
    """Remove a user's explicit permission from a repository.

    Args:
        repo_slug: Repository slug
        selected_user: User's account_id or UUID

    Returns:
        Confirmation of removal
    """
    client = get_client()
    client.delete_user_permission(repo_slug, selected_user)
    return {}


# ==================== REPOSITORY PERMISSIONS - GROUPS ====================


@mcp.tool()
@handle_bitbucket_error
@formatted
def list_group_permissions(repo_slug: str, limit: int = 50) -> dict:
    """List group permissions for a repository.

    Args:
        repo_slug: Repository slug
        limit: Maximum number of results (default: 50)

    Returns:
        List of groups with their permission levels
    """
    client = get_client()
    permissions = client.list_group_permissions(repo_slug, limit=validate_limit(limit))
    return {
        "groups": [GroupPermission.from_api(p).model_dump() for p in permissions],
    }


@mcp.tool()
@handle_bitbucket_error
@formatted
def get_group_permission(repo_slug: str, group_slug: str) -> dict:
    """Get a specific group's permission for a repository.

    Args:
        repo_slug: Repository slug
        group_slug: Group slug

    Returns:
        Group's permission level
    """
    client = get_client()
    result = client.get_group_permission(repo_slug, group_slug)
    if not result:
        return not_found_response("Group permission", group_slug)

    return GroupPermission.from_api(result).model_dump()


@mcp.tool()
@handle_bitbucket_error
@formatted
def update_group_permission(
    repo_slug: str,
    group_slug: str,
    permission: str,
) -> dict:
    """Update or add a group's permission for a repository.

    Args:
        repo_slug: Repository slug
        group_slug: Group slug
        permission: Permission level - "read", "write", or "admin"

    Returns:
        Updated permission info
    """
    client = get_client()
    result = client.update_group_permission(repo_slug, group_slug, permission)
    return {
        "group": result.get("group", {}).get("name"),
        "permission": result.get("permission"),
    }


@mcp.tool()
@handle_bitbucket_error
@formatted
def delete_group_permission(repo_slug: str, group_slug: str) -> dict:
    """Remove a group's explicit permission from a repository.

    Args:
        repo_slug: Repository slug
        group_slug: Group slug

    Returns:
        Confirmation of removal
    """
    client = get_client()
    client.delete_group_permission(repo_slug, group_slug)
    return {}


# ==================== MCP RESOURCES ====================


@mcp.resource("bitbucket://repositories")
def resource_repositories() -> str:
    """List all repositories in the workspace.

    Returns a summary of repositories for browsing.
    """
    client = get_client()
    repos = client.list_repositories(limit=50)
    lines = [f"# Repositories in {client.workspace}", ""]
    for r in repos:
        name = r.get("name", "unknown")
        desc = r.get("description", "")[:50] or "No description"
        private = "🔒" if r.get("is_private") else "🌐"
        lines.append(f"- {private} **{name}**: {desc}")
    return "\n".join(lines)


@mcp.resource("bitbucket://repositories/{repo_slug}")
def resource_repository(repo_slug: str) -> str:
    """Get detailed information about a specific repository.

    Args:
        repo_slug: Repository slug
    """
    client = get_client()
    repo = client.get_repository(repo_slug)
    if not repo:
        return f"Repository '{repo_slug}' not found"

    lines = [
        f"# {repo.get('name', repo_slug)}",
        "",
        f"**Description**: {repo.get('description') or 'No description'}",
        f"**Private**: {'Yes' if repo.get('is_private') else 'No'}",
        f"**Project**: {repo.get('project', {}).get('name', 'None')}",
        f"**Main branch**: {repo.get('mainbranch', {}).get('name', 'main')}",
        "",
        "## Clone URLs",
    ]
    for clone in repo.get("links", {}).get("clone", []):
        lines.append(f"- {clone.get('name')}: `{clone.get('href')}`")

    return "\n".join(lines)


@mcp.resource("bitbucket://repositories/{repo_slug}/branches")
def resource_branches(repo_slug: str) -> str:
    """List branches in a repository.

    Args:
        repo_slug: Repository slug
    """
    client = get_client()
    branches = client.list_branches(repo_slug, limit=30)
    lines = [f"# Branches in {repo_slug}", ""]
    for b in branches:
        name = b.get("name", "unknown")
        commit = b.get("target", {}).get("hash", "")[:7]
        lines.append(f"- **{name}** ({commit})")
    return "\n".join(lines)


@mcp.resource("bitbucket://repositories/{repo_slug}/pull-requests")
def resource_pull_requests(repo_slug: str) -> str:
    """List open pull requests in a repository.

    Args:
        repo_slug: Repository slug
    """
    client = get_client()
    prs = client.list_pull_requests(repo_slug, state="OPEN", limit=20)
    lines = [f"# Open Pull Requests in {repo_slug}", ""]
    if not prs:
        lines.append("No open pull requests")
    for pr in prs:
        pr_id = pr.get("id")
        title = pr.get("title", "Untitled")
        author = pr.get("author", {}).get("display_name", "Unknown")
        lines.append(f"- **#{pr_id}**: {title} (by {author})")
    return "\n".join(lines)


@mcp.resource("bitbucket://projects")
def resource_projects() -> str:
    """List all projects in the workspace."""
    client = get_client()
    projects = client.list_projects(limit=50)
    lines = [f"# Projects in {client.workspace}", ""]
    for p in projects:
        key = p.get("key", "?")
        name = p.get("name", "Unknown")
        desc = p.get("description", "")[:40] or "No description"
        lines.append(f"- **{key}** - {name}: {desc}")
    return "\n".join(lines)


# ==================== MCP PROMPTS ====================


@mcp.prompt()
def code_review(repo_slug: str, pr_id: int) -> str:
    """Generate a code review prompt for a pull request.

    Args:
        repo_slug: Repository slug
        pr_id: Pull request ID

    Returns:
        Prompt for reviewing the PR
    """
    return f"""Please review pull request #{pr_id} in repository '{repo_slug}'.

Use the following tools to gather information:
1. get_pull_request(repo_slug="{repo_slug}", pr_id={pr_id}) - Get PR details
2. get_pr_diff(repo_slug="{repo_slug}", pr_id={pr_id}) - Get the code changes
3. list_pr_comments(repo_slug="{repo_slug}", pr_id={pr_id}) - See existing comments

Then provide a thorough code review covering:
- Code quality and readability
- Potential bugs or edge cases
- Security concerns
- Performance considerations
- Suggestions for improvement

If you find issues, use add_pr_comment() to leave feedback on specific lines."""


@mcp.prompt()
def release_notes(repo_slug: str, base_tag: str, head: str = "main") -> str:
    """Generate release notes from commits between two refs.

    Args:
        repo_slug: Repository slug
        base_tag: Base tag or commit (e.g., "v1.0.0")
        head: Head ref (default: "main")

    Returns:
        Prompt for generating release notes
    """
    return f"""Generate release notes for repository '{repo_slug}' comparing {base_tag} to {head}.

Use these tools:
1. compare_commits(repo_slug="{repo_slug}", base="{base_tag}", head="{head}") - See changed files
2. list_commits(repo_slug="{repo_slug}", branch="{head}", limit=50) - Get recent commits

Organize the release notes into sections:
- **New Features**: New functionality added
- **Bug Fixes**: Issues that were resolved
- **Improvements**: Enhancements to existing features
- **Breaking Changes**: Changes that require user action

Format as markdown suitable for a GitHub/Bitbucket release."""


@mcp.prompt()
def pipeline_debug(repo_slug: str) -> str:
    """Debug a failed pipeline.

    Args:
        repo_slug: Repository slug

    Returns:
        Prompt for debugging pipeline failures
    """
    return f"""Help debug pipeline failures in repository '{repo_slug}'.

Use these tools:
1. list_pipelines(repo_slug="{repo_slug}", limit=5) - Get recent pipeline runs
2. get_pipeline(repo_slug="{repo_slug}", pipeline_uuid="<uuid>") - Get pipeline details
3. get_pipeline_logs(repo_slug="{repo_slug}", pipeline_uuid="<uuid>") - Get step list
4. get_pipeline_logs(repo_slug="{repo_slug}", pipeline_uuid="<uuid>", step_uuid="<step>") - Get logs

Analyze the failures and provide:
- Root cause of the failure
- Specific error messages
- Recommended fixes
- Commands to re-run the pipeline if appropriate"""


@mcp.prompt()
def repo_summary(repo_slug: str) -> str:
    """Get a comprehensive summary of a repository.

    Args:
        repo_slug: Repository slug

    Returns:
        Prompt for summarizing repository status
    """
    return f"""Provide a comprehensive summary of repository '{repo_slug}'.

Gather information using:
1. get_repository(repo_slug="{repo_slug}") - Basic repo info
2. list_branches(repo_slug="{repo_slug}", limit=10) - Active branches
3. list_pull_requests(repo_slug="{repo_slug}", state="OPEN") - Open PRs
4. list_pipelines(repo_slug="{repo_slug}", limit=5) - Recent CI/CD status
5. list_commits(repo_slug="{repo_slug}", limit=10) - Recent activity

Summarize:
- Repository description and purpose
- Current development activity
- Open pull requests needing attention
- CI/CD health
- Recent contributors"""


def main():
    """Run the MCP server."""
    mcp.run()


if __name__ == "__main__":
    main()
