"""Guards against Cursor/Claude Code agent-context drift and re-bloat.

AGENTS.md is the sole always-on instructions file for both agents; anything
that should load only for a specific area lives as a hand-maintained rule
pair (`.cursor/rules/<name>.mdc` <-> `.claude/rules/<name>.md`). See
`docs/agent-tooling.md` "Rules — Cursor vs Claude Code".
"""

import json
from pathlib import Path

import yaml


REPO_ROOT = Path(__file__).resolve().parents[2]
CURSOR_RULES_DIR = REPO_ROOT / ".cursor" / "rules"
CLAUDE_RULES_DIR = REPO_ROOT / ".claude" / "rules"
CURSOR_AGENTS_DIR = REPO_ROOT / ".cursor" / "agents"
CLAUDE_AGENTS_DIR = REPO_ROOT / ".claude" / "agents"
AGENTS_MD = REPO_ROOT / "AGENTS.md"
AGENTS_MD_LINE_BUDGET = 130

# Paths whose presence in tracked context files signals a stale reference to
# something this refactor deleted.
STALE_REFERENCE_SUBSTRINGS = (
	".cursor/rules/agent-memory.mdc",
	".cursor/rules/sdd.mdc",
	".cursor/rules/playbooks.mdc",
	".cursor/rules/graphrag-tools.mdc",
	".claude/rules/agent-memory.md",
	".claude/rules/sdd.md",
	".claude/rules/playbooks.md",
	".claude/rules/graphrag-tools.md",
	".cursor/skills/playbooks",
	".cursor/skills/hexagonal-python",
	# Installed system-wide (or legacy) and removed from the repo on 2026-12-08.
	".cursor/skills/agent-memory",
	".cursor/skills/docs-1",
	".cursor/skills/jev-memory",
	".cursor/skills/memory-1",
	".cursor/skills/sdd-feature",
	".cursor/skills/sdd-html-feature",
	"Phase Gate Protocol",
)
REMOVED_LOCAL_SKILLS = (
	"agent-memory",
	"docs-1",
	"jev-memory",
	"memory-1",
	"sdd-feature",
	"sdd-html-feature",
)
SKILLS_DIR = REPO_ROOT / ".cursor" / "skills"
SKILLS_LOCK = REPO_ROOT / "skills-lock.json"
CONTEXT_FILES_TO_SCAN = (
	AGENTS_MD,
	REPO_ROOT / "memory" / "NOW.md",
	REPO_ROOT / "memory" / "MEMORY.md",
	*CURSOR_RULES_DIR.glob("*.mdc"),
	*CLAUDE_RULES_DIR.glob("*.md"),
	*(REPO_ROOT / "docs").glob("*.md"),
	*(REPO_ROOT / "docs" / "playbooks").glob("*.md"),
)


def _split_frontmatter(text: str) -> tuple[dict, str]:
	"""Split a `---`-delimited YAML frontmatter block from the body below it."""
	assert text.startswith("---\n"), "expected a rule file to start with YAML frontmatter"
	_, frontmatter_raw, body = text.split("---\n", 2)
	return yaml.safe_load(frontmatter_raw) or {}, body


def _rule_pairs() -> list[tuple[Path, Path]]:
	cursor_rules = sorted(CURSOR_RULES_DIR.glob("*.mdc"))
	return [(path, CLAUDE_RULES_DIR / f"{path.stem}.md") for path in cursor_rules]


def test_given_cursor_rules_dir_when_listing_pairs_then_every_cursor_rule_has_a_claude_counterpart():
	# given
	pairs = _rule_pairs()

	# when / then
	assert pairs, "expected at least one Cursor rule to exist"
	for cursor_path, claude_path in pairs:
		assert claude_path.exists(), f"missing Claude Code counterpart for {cursor_path.name}"


def test_given_claude_rules_dir_when_listing_then_every_claude_rule_has_a_cursor_counterpart():
	# given
	claude_rules = sorted(CLAUDE_RULES_DIR.glob("*.md"))
	cursor_stems = {path.stem for path in CURSOR_RULES_DIR.glob("*.mdc")}

	# when / then
	assert claude_rules, "expected at least one Claude Code rule to exist"
	for claude_path in claude_rules:
		assert claude_path.stem in cursor_stems, (
			f"orphaned Claude Code rule with no Cursor counterpart: {claude_path.name}"
		)


def test_given_a_rule_pair_when_comparing_bodies_then_they_are_byte_identical():
	# given
	pairs = _rule_pairs()

	# when / then
	for cursor_path, claude_path in pairs:
		_, cursor_body = _split_frontmatter(cursor_path.read_text(encoding="utf-8"))
		_, claude_body = _split_frontmatter(claude_path.read_text(encoding="utf-8"))

		assert cursor_body == claude_body, f"rule body drifted between {cursor_path} and {claude_path}"


def test_given_a_rule_pair_when_comparing_scoping_then_always_apply_and_globs_are_equivalent():
	# given
	pairs = _rule_pairs()

	# when / then
	for cursor_path, claude_path in pairs:
		cursor_meta, _ = _split_frontmatter(cursor_path.read_text(encoding="utf-8"))
		claude_meta, _ = _split_frontmatter(claude_path.read_text(encoding="utf-8"))

		always_apply = cursor_meta.get("alwaysApply", False)
		globs = cursor_meta.get("globs")
		claude_paths = claude_meta.get("paths")

		if always_apply:
			assert globs is None, f"{cursor_path.name}: alwaysApply rules must not set globs"
			assert claude_paths is None, f"{claude_path.name}: always-on Claude rule must not set paths"
		else:
			assert globs is not None, f"{cursor_path.name}: alwaysApply: false requires globs"
			expected_paths = [globs] if isinstance(globs, str) else list(globs)
			assert claude_paths == expected_paths, (
				f"scoping mismatch between {cursor_path.name} (globs={globs!r}) "
				f"and {claude_path.name} (paths={claude_paths!r})"
			)


def test_given_cursor_rules_when_checking_frontmatter_then_no_unsupported_rule_kind_is_used():
	# given
	# Claude Code has no equivalent for Cursor's description-only "agent
	# requested" rules or manual (no globs, no alwaysApply) rules, so only
	# always-on or glob-scoped rules are allowed in this repo.
	pairs = _rule_pairs()

	# when / then
	for cursor_path, _ in pairs:
		meta, _ = _split_frontmatter(cursor_path.read_text(encoding="utf-8"))
		always_apply = meta.get("alwaysApply", False)
		globs = meta.get("globs")

		assert always_apply or globs, (
			f"{cursor_path.name}: must be alwaysApply or have globs (no agent-requested/manual rules)"
		)


def test_given_agents_md_when_counting_lines_then_it_stays_under_the_budget():
	# given
	line_count = len(AGENTS_MD.read_text(encoding="utf-8").splitlines())

	# when / then
	assert line_count <= AGENTS_MD_LINE_BUDGET, (
		f"AGENTS.md is {line_count} lines (budget {AGENTS_MD_LINE_BUDGET}) — "
		"move detail out to a skill or docs/agent-tooling.md instead of growing it in place"
	)


def test_given_tracked_context_files_when_scanning_then_no_stale_reference_to_deleted_rules_or_skills():
	# given
	offenders = []
	for path in CONTEXT_FILES_TO_SCAN:
		text = path.read_text(encoding="utf-8")
		for needle in STALE_REFERENCE_SUBSTRINGS:
			if needle in text:
				offenders.append(f"{path.relative_to(REPO_ROOT)} references deleted {needle}")

	# when / then
	assert not offenders, "\n".join(offenders)


def _agent_pairs() -> list[tuple[Path, Path]]:
	return [(path, CLAUDE_AGENTS_DIR / path.name) for path in sorted(CURSOR_AGENTS_DIR.glob("*.md"))]


def test_given_agent_dirs_when_listing_then_every_cursor_agent_has_a_claude_counterpart():
	# given
	# Claude-only agents (architect, coder, ... from agent-guild) are allowed: Cursor also reads
	# `.claude/agents/`, so they work there too. Only the hand-maintained Cursor agents need a twin.
	cursor_names = {path.name for path in CURSOR_AGENTS_DIR.glob("*.md")}
	claude_names = {path.name for path in CLAUDE_AGENTS_DIR.glob("*.md")}

	# when / then
	assert cursor_names, "expected at least one Cursor agent to exist"
	assert cursor_names <= claude_names, f"missing Claude Code counterpart for: {cursor_names - claude_names}"


def test_given_an_agent_pair_when_comparing_then_body_name_and_description_match():
	# given
	pairs = _agent_pairs()

	# when / then
	for cursor_path, claude_path in pairs:
		cursor_meta, cursor_body = _split_frontmatter(cursor_path.read_text(encoding="utf-8"))
		claude_meta, claude_body = _split_frontmatter(claude_path.read_text(encoding="utf-8"))

		assert cursor_body == claude_body, f"agent body drifted between {cursor_path} and {claude_path}"
		assert cursor_meta["name"] == claude_meta["name"] == cursor_path.stem
		assert cursor_meta["description"] == claude_meta["description"]


def test_given_the_code_grader_when_checking_access_then_it_is_read_only_on_both_hosts():
	# given
	cursor_meta, _ = _split_frontmatter((CURSOR_AGENTS_DIR / "code-grader.md").read_text(encoding="utf-8"))
	claude_meta, _ = _split_frontmatter((CLAUDE_AGENTS_DIR / "code-grader.md").read_text(encoding="utf-8"))

	# when
	claude_tools = {tool.strip() for tool in claude_meta["tools"].split(",")}

	# then
	assert cursor_meta["readonly"] is True
	assert not claude_tools & {"Edit", "Write", "NotebookEdit"}


def test_given_skills_installed_system_wide_when_listing_local_skills_then_none_of_them_is_vendored():
	# given
	local_skills = {path.name for path in SKILLS_DIR.iterdir() if path.is_dir()}

	# when
	vendored = local_skills & set(REMOVED_LOCAL_SKILLS)

	# then
	assert not vendored, f"skills installed system-wide must not be vendored in .cursor/skills: {sorted(vendored)}"


def test_given_the_skills_lock_when_reading_it_then_it_has_no_entry_for_a_removed_skill():
	# given
	locked = set(json.loads(SKILLS_LOCK.read_text(encoding="utf-8"))["skills"])

	# when
	stale = locked & set(REMOVED_LOCAL_SKILLS)

	# then
	assert not stale, f"skills-lock.json still lists removed skills: {sorted(stale)}"


def test_given_the_agent_instruction_files_when_scanning_then_none_of_them_names_a_removed_skill_or_gate():
	# given
	agent_files = [
		AGENTS_MD,
		*sorted((REPO_ROOT / ".agents").glob("*.md")),
		REPO_ROOT / ".claude" / "development-workflow.md",
		*sorted(CLAUDE_AGENTS_DIR.glob("*.md")),
		*sorted(CURSOR_AGENTS_DIR.glob("*.md")),
		*sorted((REPO_ROOT / ".codex" / "agents").glob("*.toml")),
	]
	needles = ("Phase Gate", "agent-memory", "jev-memory", "`sdd-feature`", "`sdd-html-feature`")

	# when
	offenders = [
		f"{path.relative_to(REPO_ROOT)} mentions {needle}"
		for path in agent_files
		for needle in needles
		if needle in path.read_text(encoding="utf-8")
	]

	# then
	assert not offenders, "\n".join(offenders)
