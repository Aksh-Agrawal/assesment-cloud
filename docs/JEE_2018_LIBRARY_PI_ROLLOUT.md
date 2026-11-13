# JEE Main 2018+ → My Library → Raspberry Pi rollout

## Scope and actual production state

- The existing JEE Main archive is held as private JSON objects in Supabase Storage `assessment-packs` (`jee-main-index.json` and chapter files).
- At the time of inspection, the production SQL Library had **no active JEE Main packs**; it had 90 active IAT packs (450 questions).
- The browser's JEE question/answer-check API now filters to **2018 or later** without deleting historic archive files.
- Archive indexes lacking year-specific counts return an unknown total, not a misleading zero.
- Do not delete the older archive or completed student attempts; historical evidence and immutable pack versions must remain intact.
- Question and figure redistribution requires content-rights verification. A private Storage bucket does not confer redistribution rights.

## How the new Library route works

`backend.tools.prepare_jee_pi` converts eligible JEE archive rows to versioned schema-v2 packs. Use `--chapter-practice --max-pack-size 25` to create balanced chapter practice sets while retaining any existing question topics. The original topic mode still requires verified labels for larger chapters. Preparation writes an inventory, a count file tied to the source index, and a pack manifest. Missing figures and invalid or duplicate eligible rows are listed for review and block production publication.

The existing `backend.tools.publish_jee_pi.load()` registers canonical packs in `QuestionSet`, `QuestionPack`, and `ContentVersion` and enables `StudentLibraryPublication`. After authorized publication, those packs use the existing student Library → Add to Practice → Send to Pi delivery contract. No new student/device API is required.

JEE Main browser catalog exposes the available published chapter packs; the new **Save chapter packs to My Library** action saves them to the account collection. The learner then selects a StudyProfile and uses the existing Library/Practice delivery actions. The CTA is not displayed when no published packs exist.

## Operator workflow (do not run with production secrets in a frontend or shared shell)

Use a trusted operator workstation with the backend environment, a verified authorized database role, and server-side Supabase Storage credentials. Keep the downloaded archive, figure cache, review CSV, and generated artifacts **outside Git**.

```sh
# 1. Read-only: export current private Supabase archive
python -m backend.tools.download_jee_archive /secure/work/jee-archive
# If interrupted, append --resume to continue against the same source index.

# Chapter practice sets. Omit --fetch-figures if the figure cache is already complete.
python -m backend.tools.prepare_jee_pi \
  /secure/work/jee-archive /secure/work/authorized-figure-cache \
  /secure/work/jee-chapter-practice --chapter-practice --max-pack-size 25 --fetch-figures
python -m backend.tools.publish_jee_pi_cloud /secure/work/jee-chapter-practice

# Optional topic mode: export a concept-review worksheet for chapters with >20 eligible questions
python -m backend.tools.export_jee_topic_review \
  --bank /secure/work/jee-archive --csv /secure/work/jee-topics.csv

# 3. A subject teacher reviews and fills the reviewed_topic column.
# Convert the completed worksheet to a validated question-ID -> topic map.
python -m backend.tools.export_jee_topic_review \
  --csv /secure/work/jee-topics.csv --to-map /secure/work/jee-topic-map.json

# 4. Prepare versioned, balanced topic packs using a licensed local figure cache
python -m backend.tools.prepare_jee_pi \
  /secure/work/jee-archive /secure/work/authorized-figure-cache \
  /secure/work/jee-prepared --topic-map /secure/work/jee-topic-map.json \
  --max-pack-size 15 --version 1

# 5. Dry-run validation: no SQL or Supabase writes
python -m backend.tools.publish_jee_pi_cloud /secure/work/jee-prepared
```

Before applying to production, review redistribution rights for questions, solutions, and figures, the pack manifest, the destination, and the verified backup. Review topic assignments when releasing concept-based packs. The chapter-practice manifest can be checked in a dry run even when rows are quarantined. A complete archive review can proceed with explicitly approved missing-figure exclusions when the release manifest records those question IDs in `quarantine_approval.question_ids` and pins the original inventory bytes in `quarantine_approval.inventory_sha256`. The approved IDs must match every quarantined row and be absent from the packs. Keep the original review output and record approval in a separate release directory. The generated `jee-main-verified-counts.json` is separate from the original archive index and can be placed in the private bucket during an approved release.

When those conditions are satisfied, use the same trusted environment with production configuration and the explicit apply gate:

```sh
python -m backend.tools.publish_jee_pi_cloud /secure/work/jee-prepared \
  --apply --rights-confirmed --confirm-project-ref <verified-production-project-ref>
```

This tool checks the exact Supabase project hostname, production environment and storage backend, current Alembic revision, manifest hashes, years, count, topic labels, and figure hashes before invoking the existing publication mechanism. **It has not been executed against production in this change.** Take a rollback-safe data backup and use an approved maintenance/change window.

## Tests and acceptance

Test a representative 2017 row (must be absent), 2018 and latest eligible rows (must be present), numeric and MCQ question validation, and chapters with 20, 21, 30, and 40 questions. Check teacher-approved topics, figure integrity, duplicate IDs, existing version preservation and idempotent publication.

After deployment, test the authenticated student journey:

1. Open JEE Main; verify older years are absent.
2. In a chapter with published packs, use **Save chapter packs to My Library**.
3. Open Library; select a StudyProfile; **Add to Practice**.
4. **Send to Pi**; wait for the actual device **Ready on Pi** acknowledgment.
5. Disconnect the Pi; complete an MCQ assessment; reconnect and confirm one result in the correct profile's History and Analytics.

Current implementation includes tests for API year gating and local topic-pack preparation. Full cloud/web suites, private archive conversion, production publishing and physical Pi synchronization are **not verified** by this branch alone.

## Notes

- IAT Library content and published attempt history are untouched.
- Numeric questions require a device capable of pack schema v2; preserve schema negotiation and reject incompatible devices rather than silently mis-rendering.
- Update the device software before delivering numerical packs. Older device builds can advertise schema v2 for solution figures while still accepting only multiple-choice answers.
- Source question labels are accepted only from existing metadata or a reviewed concept map; never auto-classify an unlabeled question with a guessed concept.
- Existing catalog JSON archives are immutable source materials, not normal Library packs. Publishing is the separate, controlled step that makes them downloadable.
