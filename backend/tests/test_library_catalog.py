"""Phase 2 runs entirely on fresh SQLite fixtures, with no environment database URL."""
import json
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import Session

from backend.app.api.routes.library import (
    browse,
    catalog_facets,
    detail,
    save_to_collection,
    unsave_from_collection,
)
from backend.app.api.routes.uploads import save_pack
from backend.app.db.models import (
    Attempt,
    AttemptResponse,
    Base,
    ContentVersion,
    LibrarySelection,
    QuestionPack,
    QuestionSet,
    StudentAccount,
    StudentLibraryPublication,
    StudyProfile,
)
from backend.app.services.library_catalog import catalog_query, catalog_view, ordering
from backend.app.services.storage import LocalStorageBackend


@pytest.fixture
def catalog(tmp_path):
    engine = create_engine('sqlite:///' + (tmp_path / 'catalog.db').as_posix())
    @event.listens_for(engine, "connect")
    def foreign_keys(connection, _record):
        connection.execute("PRAGMA foreign_keys=ON")
    Base.metadata.create_all(engine)
    with Session(engine, expire_on_commit=False) as session:
        now = datetime.now(UTC)
        a = StudentAccount(id=uuid4(), email='a@test', display_name='A', status='active', created_at=now, updated_at=now)
        b = StudentAccount(id=uuid4(), email='b@test', display_name='B', status='active', created_at=now, updated_at=now)
        session.add_all([a, b])
        session.flush()
        profile = StudyProfile(id=uuid4(), account_id=a.id, name='JEE', exam_context='JEE Main', status='active', created_at=now, updated_at=now)
        other_profile = StudyProfile(id=uuid4(), account_id=a.id, name='IAT', exam_context='IAT', status='active', created_at=now, updated_at=now)
        session.add_all([profile, other_profile])
        session.flush()
        storage = LocalStorageBackend(tmp_path / 'packs')
        def publish(set_id, subject='JEE Main Physics', title='Motion', chapter='Mechanics', owner=None, visible=True, version=1):
            content = json.loads(Path('content/sample_biology.json').read_text())
            content['set'].update(id=set_id, subject=subject, title=title, chapter=chapter, version=version)
            existing = session.get(QuestionSet, set_id)
            pack = save_pack(session, storage, content, now, owner_id=owner, existing=existing)
            if owner is None:
                session.add(StudentLibraryPublication(pack_id=pack.id, enabled=visible, updated_at=now))
            session.flush()
            return pack
        for name, subject in [('jee', 'JEE Main Physics'), ('iat', 'IAT Mathematics'), ('unknown', 'Biology')]:
            publish(name, subject, title='JEE Main in title only' if name == 'unknown' else name)
        publish('hidden', visible=False)
        publish('private-a', owner=a.id)
        publish('private-b', owner=b.id)
        publish('archived')
        session.get(QuestionSet, 'archived').archived = True
        session.commit()
        request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(clock=lambda: now, storage=storage)))
        yield SimpleNamespace(session=session, a=a, b=b, profile=profile, other_profile=other_profile, publish=publish, request=request, engine=engine)
    engine.dispose()


def items(c, account=None, **filters):
    return [catalog_view(r) for r in c.session.execute(catalog_query((account or c.a).id, **filters).order_by(*ordering('grouped')))]


def page(c, **kwargs):
    defaults = dict(profile_id=None, subject=None, chapter=None, search='', selected=None, saved=None, category=None, exam=None, source=None, collection=False, sort='grouped', offset=0, limit=24)
    return browse(session=c.session, account=c.a, **(defaults | kwargs))


def test_discovery_taxonomy_ownership_and_no_title_inference(catalog):
    c = catalog
    assert {p['set_id'] for p in items(c)} == {'jee', 'iat', 'unknown', 'private-a'}
    assert [p['set_id'] for p in items(c, exam='JEE Main')] == ['jee']
    assert [p['set_id'] for p in items(c, exam='IAT', subject='Mathematics')] == ['iat']
    private = items(c, source='My upload')[0]
    assert private['exam'] == 'Other' and private['subject'] == 'JEE Main Physics'
    assert 'private-a' not in {p['set_id'] for p in items(c, account=c.b)}
    assert items(c, search='in title only')[0]['exam'] == 'Other'
    assert all(p['source'] != 'Official' and 'storage_path' not in p for p in items(c))


def test_filters_pagination_sorting_and_latest(catalog):
    c = catalog
    original = c.session.scalar(select(QuestionPack).where(QuestionPack.set_id == 'jee'))
    original_bytes = c.session.scalar(select(ContentVersion.data).where(ContentVersion.pack_id == original.id))
    c.publish('jee', version=2)
    assert len(items(c, exam='JEE Main')) == 1
    assert items(c, exam='JEE Main')[0]['version'] == 2
    assert len(items(c, subject='Physics', chapter='Mechanics')) == 2  # own upload + public
    assert items(c, search='%') == []
    first = page(c, limit=1)
    second = page(c, limit=1, offset=first['next_offset'])
    assert first['items'][0]['set_id'] != second['items'][0]['set_id']
    for sort in ('grouped', 'alphabetical', 'questions', 'recent'):
        assert len(page(c, sort=sort)['items']) == 4
    assert c.session.scalar(select(ContentVersion.data).where(ContentVersion.pack_id == original.id)) == original_bytes


def test_collection_independent_of_profile_and_save_idempotent(catalog):
    c = catalog
    assert [p['set_id'] for p in items(c, collection=True)] == ['private-a']
    for _ in range(2):
        save_to_collection('jee', c.request, c.session, c.a)
    assert {p['set_id'] for p in items(c, collection=True)} == {'private-a', 'jee'}
    assert items(c, saved=True)[0]['set_id'] == 'jee'
    assert items(c, account=c.b, saved=True) == []
    c.session.add(LibrarySelection(id=uuid4(), student_account_id=c.a.id, study_profile_id=c.profile.id, set_id='jee', status='active', version_policy='latest_available', created_at=datetime.now(UTC), updated_at=datetime.now(UTC)))
    c.session.commit()
    assert page(c, profile_id=c.profile.id, selected=True)['items'][0]['selection_id']
    assert page(c, profile_id=c.other_profile.id, selected=True)['items'] == []
    unsave_from_collection('jee', c.request, c.session, c.a)
    assert page(c, profile_id=c.profile.id, selected=True)['items'][0]['saved'] is False
    assert items(c, saved=True) == []
    with pytest.raises(HTTPException):
        page(c, selected=True)


def test_foreign_profile_and_private_details_rejected(catalog):
    c = catalog
    for call in (lambda: browse(session=c.session, account=c.b, profile_id=c.profile.id),
                 lambda: detail('private-a', c.session, c.b),
                 lambda: save_to_collection('private-a', c.request, c.session, c.b)):
        with pytest.raises(HTTPException) as error:
            call()
        assert error.value.status_code == 404


def test_detail_only_returns_safe_aggregate_evidence(catalog):
    c = catalog
    response = detail('jee', c.session, c.a, c.profile.id)
    assert response['marking'] and response['topics'] and response['difficulties']
    assert response['pi_compatible'] and not response['can_edit']
    assert detail('private-a', c.session, c.a)['can_edit']
    serialized = json.dumps(response, default=str)
    for secret in ('correct_key', 'question_text', 'storage_path', 'explanation'):
        assert secret not in serialized


def test_facets_bounded_scoped_counts_and_no_pack_bytes(catalog):
    c = catalog
    one = catalog_facets(c.session, c.a, search="", exam='JEE Main', subject=None, collection=False, offset=0, limit=1)
    assert one['items'][0]['subject'] == 'Physics'
    assert one['items'][0]['sets'] == 1 and one['items'][0]['questions'] > 0
    mine = catalog_facets(c.session, c.a, search="", exam=None, subject=None, collection=True, offset=0, limit=100)
    assert len(mine['items']) == 1 and mine['items'][0]['source'] == 'My upload'


def test_catalog_query_count_constant_without_content_deserialization(catalog):
    c = catalog
    for i in range(1000):
        c.publish(f'bulk-{i}', chapter=f'Chapter {i % 60}')
    c.session.commit()
    queries = []
    def record(conn, cursor, statement, parameters, context, executemany):
        queries.append(statement)
    event.listen(c.engine, 'before_cursor_execute', record)
    try:
        result = page(c, limit=24)
        assert len(result['items']) == 24 and result['next_offset'] == 24
        assert len(queries) == 1
        assert all('content_versions.data' not in sql for sql in queries)
        queries.clear()
        response = catalog_facets(c.session, c.a, search="", exam=None, subject=None, collection=False, offset=0, limit=24)
        assert len(response['items']) == 24 and response['next_offset'] == 24
        assert len(queries) == 1 and 'content_versions.data' not in queries[0]
    finally:
        event.remove(c.engine, 'before_cursor_execute', record)

def test_batched_practice_matches_single_views_and_marks_hidden_unavailable(catalog):
    from backend.app.api.routes.library import SelectInput, add, remove, selected_content
    from backend.app.services.library import selection_view, selection_views

    c = catalog
    for set_id in ('jee', 'iat'):
        add(c.profile.id, SelectInput(set_id=set_id), c.request, c.session, c.a)
    rows = list(c.session.scalars(select(LibrarySelection).where(LibrarySelection.study_profile_id == c.profile.id)))
    expected = [selection_view(c.session, row) for row in rows]
    queries = []
    def record(_conn, _cursor, statement, _parameters, _context, _many):
        queries.append(statement)
    event.listen(c.engine, "before_cursor_execute", record)
    try:
        batch = selection_views(c.session, rows)
        assert len(queries) == 2  # all packs, all recipients/devices
        assert batch == expected
    finally:
        event.remove(c.engine, "before_cursor_execute", record)
    actual = selected_content(c.profile.id, c.session, c.a)
    assert {p["set_id"]: p for p in actual} == {p["set_id"]: p for p in expected}
    c.session.get(QuestionSet, 'jee').archived = True
    c.session.commit()
    unavailable = next(p for p in selected_content(c.profile.id, c.session, c.a) if p['set_id'] == 'jee')
    assert unavailable['pack']['availability'] == 'unavailable'
    before_bytes = list(c.session.scalars(select(ContentVersion.data)))
    remove(c.profile.id, unavailable['id'], c.request, c.session, c.a)
    assert list(c.session.scalars(select(ContentVersion.data))) == before_bytes
    assert c.session.get(LibrarySelection, unavailable['id']).status == 'removed'


def test_delivery_auth_version_update_and_removal_keep_published_bytes(catalog):
    from backend.app.api.routes.library import (
        SelectInput,
        SendInput,
        add,
        device_link,
        remove,
        send,
    )
    from backend.app.db.models import Device, ProfileContentDelivery, ProfileDeviceLink
    from backend.app.services.library import delivery_for_pack, selection_view, selection_views

    c = catalog
    now = datetime.now(UTC)
    device = Device(device_id=uuid4(), display_name='Fixture Pi', status='active', created_at=now)
    c.session.add(device)
    c.session.flush()
    link = ProfileDeviceLink(id=uuid4(), student_account_id=c.a.id, study_profile_id=c.profile.id,
        device_id=device.id, local_profile_id='local', status='active', created_at=now, updated_at=now)
    c.session.add(link)
    c.session.commit()
    actor = SimpleNamespace(database_id=device.id)
    selection = add(c.profile.id, SelectInput(set_id='jee'), c.request, c.session, c.a)
    send(c.profile.id, selection['id'], SendInput(link_id=link.id), c.request, c.session, c.a)
    delivery, pack = delivery_for_pack(c.session, link, 'jee', 1)
    assert device_link(c.session, actor, link.id, 'local').id == link.id
    with pytest.raises(HTTPException):
        device_link(c.session, actor, link.id, 'another-local-profile')
    delivery.status = 'installed'
    delivery.acknowledged_pack_id = pack.id
    c.session.commit()
    row = c.session.get(LibrarySelection, selection['id'])
    assert selection_views(c.session, [row]) == [selection_view(c.session, row)]
    assert selection_view(c.session, row)['deliveries'][0]['status'] == 'installed'
    c.publish('jee', version=2)
    c.session.commit()
    current = selection_view(c.session, row)['deliveries'][0]
    assert current['status'] == 'queued' and current['update_available']
    link.status = 'revoked'
    c.session.commit()
    assert selection_view(c.session, row)['deliveries'][0]['status'] == 'revoked'
    with pytest.raises(HTTPException):
        device_link(c.session, actor, link.id, 'local')
    link.status = 'active'
    c.session.commit()
    remove(c.profile.id, row.id, c.request, c.session, c.a)
    c.session.refresh(delivery)
    assert delivery.operation == 'remove' and delivery.status == 'removal_requested'
    assert c.session.scalar(select(QuestionPack.id).where(QuestionPack.id == pack.id)) == pack.id
    assert c.session.scalar(select(ProfileContentDelivery.id)) == delivery.id
    with pytest.raises(HTTPException):
        delivery_for_pack(c.session, link, 'jee', 2)


def test_legacy_iat_namespace_and_sample_allowlist(catalog):
    c = catalog
    c.publish('iat-legacy-physics', subject='Physics')
    c.publish('not-an-iat-bank', subject='Physics', title='IAT official examination paper')
    c.publish('demo-sample-1', subject='Biology')
    c.publish('title-sample', subject='Biology', title='Sample in title only')
    c.session.commit()
    assert {p['set_id'] for p in items(c, exam='IAT')} == {'iat', 'iat-legacy-physics'}
    assert [p['set_id'] for p in items(c, source='Sample')] == ['demo-sample-1']
    assert items(c, search='official examination')[0]['exam'] == 'Other'


def test_remove_and_private_version_edit_preserve_pinned_attempt(catalog):
    from backend.app.api.routes.library import SelectInput, add, remove

    c = catalog
    now = datetime.now(UTC)
    attempt = Attempt(device_attempt_id=uuid4(), study_profile_id=c.profile.id, source='web',
        ownership_state='owned', payload_version=1, profile_id=str(c.profile.id),
        question_set_id='private-a', question_set_version=1,
        marking_correct=4, marking_wrong=-1, marking_skip=0, started_at=now, completed_at=now,
        duration_ms=100, score=4, payload_hash='a' * 64, created_at=now)
    c.session.add(attempt)
    c.session.flush()
    response = AttemptResponse(attempt_id=attempt.id, device_response_id='answer-1', question_id='q1',
        selected_key='A', confidence='sure', is_correct=True, response_time_ms=100, marked_review=False)
    c.session.add(response)
    c.session.commit()
    c.session.refresh(attempt)
    c.session.refresh(response)
    before_attempt = {col.name: getattr(attempt, col.name) for col in Attempt.__table__.columns}
    before_response = {col.name: getattr(response, col.name) for col in AttemptResponse.__table__.columns}
    selection = add(c.profile.id, SelectInput(set_id='private-a'), c.request, c.session, c.a)
    original = c.session.scalar(select(ContentVersion.data).where(ContentVersion.set_id == 'private-a'))
    c.publish('private-a', version=2, owner=c.a.id)
    c.session.commit()
    remove(c.profile.id, selection['id'], c.request, c.session, c.a)
    c.session.refresh(attempt)
    c.session.refresh(response)
    assert {col.name: getattr(attempt, col.name) for col in Attempt.__table__.columns} == before_attempt
    assert {col.name: getattr(response, col.name) for col in AttemptResponse.__table__.columns} == before_response
    assert c.session.scalar(select(ContentVersion.data).where(ContentVersion.set_id == 'private-a', ContentVersion.version == 1)) == original
    assert c.session.get(QuestionSet, 'private-a').owner_account_id == c.a.id


def test_local_audit_counts_public_metadata_without_private_titles(catalog, monkeypatch, capsys):
    from backend.tools.audit_library_catalog import audit

    c = catalog
    report = audit(c.session)
    assert report['private_sets'] == 2 and report['question_sets'] == 7
    assert report['public_latest_sets'] == 3
    assert report['exam_set_counts'] == {'JEE Main': 1, 'IAT': 1, 'Other': 1}
    assert 'private-a' not in json.dumps(report)
    import sqlite3
    import sys

    from backend.tools.audit_library_catalog import main

    opened = []
    connect = sqlite3.connect
    def readonly_connect(database_path, **kwargs):
        opened.append((database_path, kwargs))
        return connect(database_path, **kwargs)
    monkeypatch.setattr(sqlite3, "connect", readonly_connect)
    monkeypatch.setattr(sys, "argv", ["audit", "--snapshot", c.engine.url.database])
    main()
    assert json.loads(capsys.readouterr().out)["public_latest_sets"] == 3
    assert opened and all("mode=ro" in uri and options.get("uri") for uri, options in opened)


def test_folder_facets_match_filtered_catalog_and_enforce_profile_ownership(catalog):
    c = catalog
    def facets(account=None, **filters):
        defaults = dict(profile_id=None, exam=None, subject=None, search='', selected=None,
                        saved=None, source=None, collection=False, offset=0, limit=100)
        return catalog_facets(c.session, account or c.a, **(defaults | filters))
    save_to_collection('jee', c.request, c.session, c.a)
    c.session.add(LibrarySelection(id=uuid4(), student_account_id=c.a.id,
        study_profile_id=c.profile.id, set_id='jee', status='active',
        version_policy='latest_available', created_at=datetime.now(UTC), updated_at=datetime.now(UTC)))
    c.session.commit()
    for filters in (dict(saved=True), dict(search='jee'), dict(source='My upload'),
                    dict(collection=True), dict(profile_id=c.profile.id, selected=True),
                    dict(profile_id=c.other_profile.id, selected=True)):
        expected = page(c, **filters)['items']
        actual = facets(**filters)['items']
        assert sum(f['sets'] for f in actual) == len(expected)
        assert sum(f['questions'] for f in actual) == sum(p['question_count'] for p in expected)
    with pytest.raises(HTTPException) as forbidden:
        facets(account=c.b, profile_id=c.profile.id, selected=True)
    assert forbidden.value.status_code == 404
    with pytest.raises(HTTPException) as missing:
        facets(selected=True)
    assert missing.value.status_code == 422


def test_general_practice_folder_does_not_include_other_chapters(catalog):
    c = catalog
    legacy = c.publish('general-biology', subject='Biology', chapter='General')
    legacy.chapter = ''  # Historical metadata can be incomplete; published bytes stay intact.
    c.session.flush()
    c.publish('cell-biology', subject='Biology', chapter='Cells')
    assert [p['set_id'] for p in page(c, subject='Biology', chapter='')['items']] == ['general-biology']
    assert [p['set_id'] for p in page(c, subject='Biology', chapter='Cells')['items']] == ['cell-biology']
