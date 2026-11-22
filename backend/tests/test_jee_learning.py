"""JEE archive -> profile history -> same-subtopic recovery -> retention."""
import json
from copy import deepcopy
from datetime import timedelta
from pathlib import Path
from uuid import UUID, uuid4

from sqlalchemy import func, select

from backend.app.db.models import Attempt, PracticeSession
from backend.tests.test_student_identity import BASE, ORIGIN, PASSWORD, create, register

CHAPTER = 'a' * 24
QIDS = [f'{index:024x}' for index in range(100, 106)]


def seed(client):
    chapter = {'id': CHAPTER, 'subject': 'Chemistry', 'title': 'General Organic Chemistry',
               'years': [2026], 'count': len(QIDS)}
    rows = [{
        'id': qid, 'paper': 'JEE Main 2026 Shift 1', 'year': 2026, 'kind': 'choice',
        'prompt': f'<p>Question {index}: how many stereogenic carbon atoms occur in butan-2-ol?</p>',
        'options': [{'key': key, 'text': text} for key, text in zip('ABCD', ['One', 'Zero', 'Two', 'Three'], strict=True)],
        'answer': 'A', 'solution': '<p>Carbon 2 has four different substituents.</p>',
    } for index, qid in enumerate(QIDS)]
    rows[-1].update(kind='numeric', prompt='Enter the number of stereogenic carbon atoms in butan-2-ol.',
                    options=[], answer='1.00')
    storage = client.app.state.storage
    storage.put('jee-main-index.json', json.dumps({'chapters': [chapter]}).encode())
    storage.put(f'jee-main-{CHAPTER}.json', json.dumps(rows).encode())
    storage.put('jee-main-annotations.json', json.dumps({'questions': {
        qid: {'subtopic': 'Stereoisomerism', 'difficulty': 3 if index != 1 else 5, 'status': 'provisional'}
        for index, qid in enumerate(QIDS)
    }}).encode())
    register(client)
    return create(client, 'JEE')


def answer(client, profile, question=QIDS[0], answer='B', confidence='sure', attempt=None):
    body = {'question_id': question, 'answer': answer, 'profile_id': profile['id'],
            'confidence': confidence, 'attempt_id': attempt or str(uuid4()), 'response_time_ms': 1200}
    return client.post(BASE + f'/jee-main/chapters/{CHAPTER}/check', headers=ORIGIN, json=body), body


def test_archive_answers_are_owned_idempotent_pinned_learning_evidence(client):
    profile = seed(client)
    reply, body = answer(client, profile)
    assert reply.status_code == 200, reply.text
    assert reply.json()['correct'] is False
    assert reply.json()['topic'] == 'Stereoisomerism'
    assert client.post(BASE + f'/jee-main/chapters/{CHAPTER}/check', headers=ORIGIN, json=body).json() == reply.json()
    with client.app.state.session_factory() as session:
        assert session.scalar(select(func.count()).select_from(Attempt)) == 1
        draft = session.get(PracticeSession, UUID(body['attempt_id']))
        assert draft.content_snapshot['jee_labels'][QIDS[0]]['status'] == 'provisional'
    history = client.get(BASE + '/history/' + body['attempt_id']).json()
    assert history['study_profile_id'] == profile['id'] and history['rich_text']
    assert history['content_origin'] == 'jee_archive'
    assert history['review'][0]['topic'] == 'Stereoisomerism'
    assert history['review'][0]['difficulty'] == 3
    assert history['review'][0]['response_time_ms'] == 1200
    assert history['review'][0]['is_correct'] is False
    assert '<p>' in history['review'][0]['question_text']
    analytics = BASE + f"/profiles/{profile['id']}/analytics"
    knowledge = client.get(analytics + '/knowledge').json()
    assert knowledge['overall']['quadrants']['confident_wrong'] == 1
    [concept] = client.get(analytics).json()['recovery']
    assert concept['topic'] == 'Stereoisomerism' and concept['can_start']
    assert not concept['can_send_to_pi']  # Archive figures remain browser-native.
    assert client.post(BASE + f'/jee-main/chapters/{CHAPTER}/check', headers=ORIGIN,
                       json={**body, 'answer': 'A'}).status_code == 409
    assert client.post(BASE + f'/jee-main/chapters/{CHAPTER}/check', headers=ORIGIN,
                       json={k: v for k, v in body.items() if k != 'profile_id'}).status_code == 422
    # Annotation edits affect future evidence, never a completed snapshot or replay.
    client.app.state.storage.put('jee-main-annotations.json', json.dumps({'questions': {
        QIDS[0]: {'subtopic': 'A changed label', 'difficulty': 5}
    }}).encode())
    assert client.get(BASE + '/history/' + body['attempt_id']).json()['review'][0]['topic'] == 'Stereoisomerism'
    assert client.post(BASE + f'/jee-main/chapters/{CHAPTER}/check', headers=ORIGIN, json=body).json() == reply.json()
    register(client, 'stranger@example.test')
    assert client.post(BASE + f'/jee-main/chapters/{CHAPTER}/check', headers=ORIGIN, json=body).status_code == 404
    assert client.get(BASE + '/history/' + body['attempt_id']).status_code == 404


def test_archive_recovery_uses_fresh_nearest_difficulty_and_schedules_retention(client):
    profile = seed(client)
    reply, _ = answer(client, profile)
    assert reply.status_code == 200, reply.text
    path = BASE + f"/profiles/{profile['id']}/analytics"
    [concept] = client.get(path).json()['recovery']
    check = client.post(path + '/recovery/' + concept['id'] + '/start', headers=ORIGIN,
                        json={'attempt_id': str(uuid4()), 'stage': concept['stage']})
    assert check.status_code == 201, check.text
    draft = check.json()
    assert draft['rich_text'] and draft['question_order'][0] not in QIDS[:2]
    progress = deepcopy(draft['progress'])
    progress['responses'][0].update(selected_key='A', confidence='sure')
    progress['phase'] = 'submit_confirm'
    saved = client.patch(BASE + '/practice/' + draft['attempt_id'], headers=ORIGIN,
                         json={'revision': 0, 'mutation_id': str(uuid4()), 'progress': progress})
    assert saved.status_code == 200, saved.text
    result = client.post(BASE + '/practice/' + draft['attempt_id'] + '/submit', headers=ORIGIN,
                         json={'revision': saved.json()['revision']})
    assert result.status_code == 200, result.text
    assert result.json()['result']['verified_recovery'] == ['Stereoisomerism']
    [retention] = client.get(path).json()['retention']
    assert retention['day'] == 3 and retention['status'] == 'upcoming'


def test_direct_fresh_archive_answers_complete_recovery_and_retention(client):
    profile = seed(client)
    initial = client.app.state.clock()
    client.app.state.clock = lambda: initial
    assert answer(client, profile)[0].status_code == 200
    client.app.state.clock = lambda: initial + timedelta(seconds=2)
    assert answer(client, profile, QIDS[2], 'A')[0].status_code == 200
    path = BASE + f"/profiles/{profile['id']}/analytics"
    [retention] = client.get(path).json()['retention']
    assert retention['day'] == 3
    # Re-answering the same question is not fresh retention evidence.
    client.app.state.clock = lambda: initial + timedelta(days=3, seconds=5)
    assert client.post(BASE + "/auth/login", headers=ORIGIN, json={"email": "a@example.com", "password": PASSWORD}).status_code == 200
    assert answer(client, profile, QIDS[2], 'A')[0].status_code == 200
    assert client.get(path).json()['retention'][0]['day'] == 3
    assert answer(client, profile, QIDS[3], 'A')[0].status_code == 200
    assert client.get(path).json()['retention'][0]['day'] == 7


def test_numeric_archive_answer_is_saved_and_invalid_answers_are_rejected(client):
    profile = seed(client)
    assert answer(client, profile, QIDS[-1], 'NaN')[0].status_code == 422
    result, _ = answer(client, profile, QIDS[-1], '1.0', 'not_sure')
    assert result.status_code == 200, result.text
    assert result.json()['correct'] is True
    history = client.get(BASE + '/history/' + result.json()['attempt_id']).json()
    assert history['result']['correct'] == 1
    assert history['review'][0]['selected_key'] == '1.0'


def test_existing_published_packs_pin_current_subtopics_for_new_practice_only(client):
    from backend.tests.test_library import publish

    profile = seed(client)
    pack = json.loads(Path('content/sample_biology.json').read_bytes())
    pack['set'].update(id='jee-main-pi-' + CHAPTER, subject='JEE Main Chemistry',
                       title='JEE Main organic practice', chapter='General Organic Chemistry')
    question = pack['questions'][0]
    question.update(id=QIDS[2], topic='General Organic Chemistry', difficulty=5)
    pack['questions'] = [question]
    publish(client, pack=pack)
    path = BASE + f"/profiles/{profile['id']}"
    assert client.post(path + '/library', headers=ORIGIN,
                       json={'set_id': pack['set']['id']}).status_code == 201
    setup = client.get(path + '/practice/setup', params={'set_id': pack['set']['id']})
    assert setup.status_code == 200, setup.text
    assert setup.json()['facets'][0]['topic'] == 'Stereoisomerism'
    assert setup.json()['facets'][0]['difficulty'] == 'standard'
    started = client.post(path + '/practice/start', headers=ORIGIN, json={
        'attempt_id': str(uuid4()), 'set_id': pack['set']['id'],
        'configuration': {'pack_version': 1, 'topic': 'Stereoisomerism', 'difficulty': 'standard'},
    })
    assert started.status_code == 201, started.text
    with client.app.state.session_factory() as session:
        draft = session.get(PracticeSession, UUID(started.json()['attempt_id']))
        assert draft.content_snapshot['questions'][0]['topic'] == 'Stereoisomerism'
        assert draft.content_snapshot['questions'][0]['difficulty'] == 3
    client.app.state.storage.put('jee-main-annotations.json', json.dumps({'questions': {
        QIDS[2]: {'subtopic': 'Changed later', 'difficulty': 1}
    }}).encode())
    with client.app.state.session_factory() as session:
        draft = session.get(PracticeSession, UUID(started.json()['attempt_id']))
        assert draft.content_snapshot['questions'][0]['topic'] == 'Stereoisomerism'


def test_pack_export_carries_sidecar_subtopic_and_difficulty(tmp_path):
    from backend.tests.test_jee_pack_preparation import source_question
    from backend.tools.prepare_jee_pi import prepare

    bank, cache, output = (tmp_path / name for name in ('bank', 'cache', 'out'))
    bank.mkdir()
    cache.mkdir()
    chapter = {'id': CHAPTER, 'title': 'General Organic Chemistry', 'subject': 'Chemistry'}
    source = source_question(100, 2026)
    (bank / 'jee-main-index.json').write_text(json.dumps({'chapters': [chapter]}))
    (bank / f'jee-main-{CHAPTER}.json').write_text(json.dumps([source]))
    (bank / 'jee-main-annotations.json').write_text(json.dumps({'questions': {
        source['id']: {'subtopic': 'Stereoisomerism', 'difficulty': 5, 'status': 'provisional'}
    }}))
    assert prepare(bank, cache, output, version=2, chapter_practice=True) == (1, 0)
    [manifest] = json.loads((output / 'jee-main-pi-publication.json').read_text())['packs']
    pack = json.loads((output / (manifest['set_id'] + '.json')).read_text())
    assert pack['questions'][0]['topic'] == 'Stereoisomerism'
    assert pack['questions'][0]['difficulty'] == 5
