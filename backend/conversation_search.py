"""Full-text search across all saved conversations."""


def search_conversations(sm, query: str, max_results: int = 20) -> list[dict]:
    """Search all saved conversations by title + message content.

    Returns list of dicts:
        {conv_id, title, snippet, match_role}
    """
    if not query or len(query) < 2:
        return []

    q = query.lower()
    results = []

    for conv in sm.load_conversations():
        conv_id = conv.get("id", "")
        title = conv.get("title", "Untitled")

        # Title match takes priority
        if q in title.lower():
            results.append({
                "conv_id": conv_id,
                "title": title,
                "snippet": f"Title: {title}",
                "match_role": "title",
            })
            if len(results) >= max_results:
                break
            continue

        # Message content match (search active branch)
        branch = conv.get("current_branch", "main")
        messages = (
            conv.get("messages_by_branch", {}).get(branch)
            or conv.get("messages", [])
        )
        for msg in messages:
            content = msg.get("content", "")
            if not isinstance(content, str):
                continue
            idx = content.lower().find(q)
            if idx == -1:
                continue
            # Extract ±60 chars around match for snippet
            start = max(0, idx - 60)
            end = min(len(content), idx + len(query) + 60)
            snippet = content[start:end].replace("\n", " ").strip()
            if start > 0:
                snippet = "…" + snippet
            if end < len(content):
                snippet = snippet + "…"

            results.append({
                "conv_id": conv_id,
                "title": title,
                "snippet": snippet,
                "match_role": msg.get("role", ""),
            })
            break  # one match per conversation

        if len(results) >= max_results:
            break

    return results
