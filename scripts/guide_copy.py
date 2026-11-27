"""Reader-facing text shared by the single-episode page and the chat response."""
from guide_media import read


def action_text(action):
    return action if isinstance(action, str) else action["text"]


def opening_claims(guide):
    if guide.get("lead"):
        return guide["lead"]
    for step in guide["steps"]:
        for field in ("spoken", "screen", "conditions"):
            if step.get(field):
                return step[field][:1]
    return guide["principles"][:1]


def brief(root, number):
    from guide_render import clock, publication_gaps, read_chapter_file, validate

    episodes = read(root / "series.json")["episodes"]
    episode = next((row for row in episodes if row["number"] == number), None)
    if not episode:
        raise ValueError(f"没有第 {number} 集")
    if episode["state"] in {"failed", "pending"}:
        raise ValueError("本集尚无可用正文：" + " ".join(episode.get("gaps", [])))
    evidence = read_chapter_file(episode["evidence"], "证据")
    guide = read_chapter_file(episode["guide"], "指南")
    records = validate(guide, evidence)
    print(evidence["title"])
    seen = set()

    def write(text):
        if text and text not in seen:
            print(text)
            seen.add(text)

    for item in opening_claims(guide):
        write(item["text"])
    for gap in dict.fromkeys(publication_gaps(episode, evidence) + guide.get("limits", [])):
        write("待核对 · " + gap)
    for i, step in enumerate(guide["steps"], 1):
        if i > 1:
            seen.clear()
        times = [records[ref]["t"] for ref in step["refs"] if "t" in records[ref]]
        stamp = (" · " + clock(min(times))) if times else ""
        print(f"\n{i}. {step['title']}{stamp}")
        for group in ("spoken", "screen", "conditions"):
            for item in step.get(group, []):
                write(item["text"])
        for action in step["actions"]:
            write(action_text(action))
        if step.get("example"):
            write("编辑示例 · " + step["example"])
        write("完成标志 · " + step["checkpoint"])
        for branch in step.get("branches", []):
            write(f"遇到“{branch['when']}”时，转到第 {branch['to']} 步。")
    seen.clear()
    for field, label in (("principles", "可复用的方法"), ("endnotes", "片中补充")):
        items = [item["text"] for item in guide.get(field, []) if item["text"] not in seen]
        if items:
            print("\n" + label)
            for item in items:
                write(item)
