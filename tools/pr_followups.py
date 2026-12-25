#!/usr/bin/env python3
"""List public pull requests that may need a follow-up."""

import argparse
import json
import re
import subprocess

QUERY = """
query($filter: String!, $endCursor: String) {
  search(query: $filter, type: ISSUE, first: 50, after: $endCursor) {
    issueCount
    pageInfo { hasNextPage endCursor }
    nodes {
      ... on PullRequest {
        title url isDraft reviewDecision
        repository { isPrivate }
        commits(last: 1) {
          nodes { commit { statusCheckRollup { state } } }
        }
      }
    }
  }
}
"""

STATUSES = (
    "Changes requested",
    "Failing checks",
    "Draft",
    "Checks running",
    "Awaiting review",
    "Approved",
    "Open",
)


def gh_api(*arguments):
    result = subprocess.run(
        ["gh", "api", "--hostname", "github.com", *arguments],
        check=True,
        stdout=subprocess.PIPE,
        text=True,
    )
    return json.loads(result.stdout)


def status(pull):
    commits = pull["commits"]["nodes"]
    checks = (commits[0]["commit"]["statusCheckRollup"] if commits else None) or {}
    decision = pull["reviewDecision"]
    if decision == "CHANGES_REQUESTED":
        return "Changes requested"
    if checks.get("state") in {"FAILURE", "ERROR"}:
        return "Failing checks"
    if pull["isDraft"]:
        return "Draft"
    if checks.get("state") in {"PENDING", "EXPECTED"}:
        return "Checks running"
    return {"REVIEW_REQUIRED": "Awaiting review", "APPROVED": "Approved"}.get(decision, "Open")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("login", nargs="?", help="GitHub login (defaults to the authenticated account)")
    parser.add_argument("--attention", action="store_true", help="show only changes requested or failing checks")
    args = parser.parse_args()

    try:
        login = args.login or gh_api("user")["login"]
        if not re.fullmatch(r"[A-Za-z0-9-]+", login):
            parser.error("provide a GitHub username")
        pages = gh_api(
            "graphql", "--paginate", "--slurp",
            "-f", "query=" + QUERY,
            "-f", f"filter=is:pr is:open is:public author:{login} sort:updated-desc",
        )
    except FileNotFoundError:
        parser.exit(1, "Install the GitHub CLI and run gh auth login first.\n")
    except subprocess.CalledProcessError as error:
        parser.exit(error.returncode, "The GitHub API request failed.\n")

    groups = {label: {} for label in STATUSES}
    for page in pages:
        for pull in page["data"]["search"]["nodes"]:
            if pull and pull.get("repository") and not pull["repository"]["isPrivate"]:
                title = "".join(char for char in pull["title"] if char.isprintable() or char.isspace())
                groups[status(pull)][pull["url"]] = " ".join(title.split())

    shown = STATUSES[:2] if args.attention else STATUSES
    if not any(groups[label] for label in shown):
        print(f"No matching open public pull requests for {login}.")
    for label in shown:
        if groups[label]:
            print(label)
            for url, title in groups[label].items():
                print(f"  {title}\n  {url}")
    if pages and pages[0]["data"]["search"]["issueCount"] > 1000:
        print("GitHub Search limits this report to the first 1,000 matches.")


if __name__ == "__main__":
    main()
