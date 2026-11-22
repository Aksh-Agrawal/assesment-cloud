"""Chemistry-specific regression for removed questions in adaptive practice."""
import json
from copy import deepcopy
from pathlib import Path
from uuid import uuid4

from backend.app.services.jee_scope import EXCLUDED_QUESTION_IDS
from backend.tests.test_library import publish
from backend.tests.test_student_identity import BASE, ORIGIN, create, register


def test_recovery_never_reintroduces_removed_questions(client):
    pack = json.loads(Path('content/sample_biology.json').read_bytes())
    pack['set'].update(id='jee-main-learning-probe-original', subject='JEE Main Chemistry',
                       chapter='General Organic Chemistry', title='Chemistry learning probe')
    template = pack['questions'][0]
    template.update(id='learning-baseline', topic='Stereoisomerism', difficulty=3,
                    question_text='How many stereogenic carbon atoms are present in 2-butanol?',
                    options=[{'key': key, 'text': text} for key, text in
                             zip('ABCD', ('One', 'Zero', 'Two', 'Three'), strict=True)],
                    correct_key='A', explanation='Carbon 2 has four different substituents.')
    pack['questions'] = [template]
    publish(client, pack=pack)
    register(client)
    profile = create(client, 'JEE')
    path = BASE + f"/profiles/{profile['id']}"
    assert client.post(path + '/library', headers=ORIGIN,
                       json={'set_id': pack['set']['id']}).status_code == 201
    start = client.post(path + '/practice/start', headers=ORIGIN,
                        json={'attempt_id': str(uuid4()), 'set_id': pack['set']['id']})
    assert start.status_code == 201, start.text
    draft = start.json()
    progress = deepcopy(draft['progress'])
    wrong = next(option['key'] for option in template['options'] if option['key'] != template['correct_key'])
    progress['responses'][0].update(selected_key=wrong, confidence='sure')
    progress['phase'] = 'submit_confirm'
    saved = client.patch(BASE + '/practice/' + draft['attempt_id'], headers=ORIGIN,
                         json={'revision': draft['revision'], 'mutation_id': str(uuid4()), 'progress': progress})
    assert saved.status_code == 200, saved.text
    submitted = client.post(BASE + '/practice/' + draft['attempt_id'] + '/submit', headers=ORIGIN,
                            json={'revision': saved.json()['revision']})
    assert submitted.status_code == 200, submitted.text
    excluded_id = sorted(EXCLUDED_QUESTION_IDS)[0]
    fresh = deepcopy(pack)
    fresh['set']['id'] = 'jee-main-learning-probe-candidate'
    fresh['questions'][0].update(id=excluded_id,
        question_text='Which carbon atom in 2-butanol is bonded to four different substituents?')
    publish(client, pack=fresh)
    [concept] = client.get(path + '/analytics').json()['recovery']
    assert concept['topic'] == 'Stereoisomerism'
    check = client.post(path + '/analytics/recovery/' + concept['id'] + '/start', headers=ORIGIN,
                        json={'attempt_id': str(uuid4()), 'stage': concept['stage']})
    assert check.status_code == 409 or not EXCLUDED_QUESTION_IDS.intersection(check.json().get('question_order', [])), (
        f"Recovery offered removed question: {check.json().get('question_order')}")

    assert check.status_code == 409
    [unavailable] = client.get(path + '/analytics').json()['recovery']
    assert not unavailable['can_start']
    # Add both a repeated-text distractor and fresh candidates of different difficulty.
    fresh['questions'].extend([
        dict(template, id='chemistry-duplicate-copy', position=2),
        dict(template, id='chemistry-fresh-standard', position=3,
             question_text='In CH3CH(OH)CH2CH3, how many carbon atoms have four different substituents?'),
        dict(template, id='chemistry-fresh-challenge', position=4, difficulty=5,
             question_text='How many enantiomer pairs exist for a molecule with exactly one stereogenic carbon?' ),
    ])
    publish(client, version=2, pack=fresh)
    assert client.post(path + "/library", headers=ORIGIN,
                       json={"set_id": fresh["set"]["id"]}).status_code == 201
    [ready] = client.get(path + '/analytics').json()['recovery']
    assert ready['recommendation']['available_questions'] == 2
    followup = client.post(path + '/analytics/recovery/' + ready['id'] + '/start', headers=ORIGIN,
                           json={'attempt_id': str(uuid4()), 'stage': ready['stage']})
    assert followup.status_code == 201, followup.text
    assert followup.json()['question_order'] == ['chemistry-fresh-standard']
    ordinary = client.post(path + '/practice/start', headers=ORIGIN,
                           json={'attempt_id': str(uuid4()), 'set_id': fresh['set']['id']})
    assert ordinary.status_code == 201, ordinary.text
    assert not EXCLUDED_QUESTION_IDS.intersection(ordinary.json()['question_order'])

    followup = followup.json()
    progress = deepcopy(followup['progress'])
    progress['responses'][0].update(selected_key=template['correct_key'], confidence='sure')
    progress['phase'] = 'submit_confirm'
    saved = client.patch(BASE + '/practice/' + followup['attempt_id'], headers=ORIGIN,
                         json={'revision': followup['revision'], 'mutation_id': str(uuid4()), 'progress': progress})
    assert saved.status_code == 200, saved.text
    result = client.post(BASE + '/practice/' + followup['attempt_id'] + '/submit', headers=ORIGIN,
                         json={'revision': saved.json()['revision']})
    assert result.status_code == 200, result.text
    assert result.json()['result']['verified_recovery'] == ['Stereoisomerism']
    [retention] = client.get(path + '/analytics').json()['retention']
    assert retention['day'] == 3 and retention['status'] == 'upcoming'
