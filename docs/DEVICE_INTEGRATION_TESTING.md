# Device/cloud integration tests

The authenticated cross-repository tests are in `backend/tests/test_unified_device_sync.py`.
They create a temporary SQLite cloud database and temporary device SQLite database, then
bridge the real device HTTP client to the cloud FastAPI test app. No production account,
cloud deployment, or device database is used.

Run from the cloud repository root after installing `backend/requirements.lock`, the
device `.[gui]` extra, pytest and the system Qt shared libraries:

```sh
DEVICE_REPO_PATH=../startup QT_QPA_PLATFORM=offscreen \
  python -m pytest -q backend/tests/test_unified_device_sync.py
```

The Windows/Python 3.14 hang was traced with `faulthandler`: it occurs before the test
body, while Starlette `TestClient` starts AnyIO's blocking portal and Python's Windows
asyncio event loop waits in `socket._fallback_socketpair()`/`accept()`. Switching from
Proactor to Selector did not avoid the same standard-library socketpair fallback. It is
therefore a host event-loop startup issue, not a cloud request deadlock. The local WSL
runtime was inaccessible in this environment.

`.github/workflows/device-cloud-integration.yml` runs this suite on Ubuntu with Python
3.13 and checks out the device repository's `main` branch beside the cloud repository.
The job has been added but was not run from this workspace. A green GitHub Actions run
after both repositories' changes are available is required before calling the cross-repo
suite passed. The backend unit/authorization tests also run in the existing Linux backend
workflow.

Coverage includes Pi upload and cloud acknowledgement, web History down-sync, attempt
detail retrieval, profile isolation, UUID reconciliation, echo deduplication, temporary
offline practice/restart, interruption/retry, and recovery delivery followed by result
upload. The backend device-detail route tests additionally cover unfinished attempts,
missing credentials, unrelated devices, archived profiles, revoked links, and foreign
StudyProfiles.
