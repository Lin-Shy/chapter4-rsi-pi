"""Pure scored-evidence checks. No inference, deployment, file IO, or grading."""
FIELDS = ('amount', 'decision', 'evidence')


def _validate(panel, expected_sources):
    if len(panel) != expected_sources:
        raise ValueError('Wrong number of source observations')
    sources, observations = set(), set()
    for row in panel:
        source = row['source_id']
        if not isinstance(source, str) or not source or source in sources:
            raise ValueError('Source identities must be nonempty and unique')
        sources.add(source)
        for role in ('parent', 'candidate'):
            item = row[role]
            fields = item['fields']
            if set(fields) != set(FIELDS) or any(type(v) is not bool for v in fields.values()):
                raise ValueError('Expected all three independently scored Boolean fields')
            if type(item['artifact_present']) is not bool:
                raise ValueError('Artifact presence must be explicit')
            if not item['artifact_present'] and any(fields.values()):
                raise ValueError('Missing artifact cannot have a passing field')
            observation = item['observation_id']
            if not isinstance(observation, str) or not observation or observation in observations:
                raise ValueError('Each execution needs a distinct observation identity')
            observations.add(observation)
    return sources, observations


def _measure(panel, proposal_valid, policy_changed):
    if type(proposal_valid) is not bool or type(policy_changed) is not bool:
        raise ValueError('Proposal validity and policy change must be explicit Booleans')
    losses, gains = [], []
    before, after = 0, 0
    missing = []
    for row in panel:
        parent, child = row['parent']['fields'], row['candidate']['fields']
        old_complete, new_complete = all(parent.values()), all(child.values())
        before += old_complete
        after += new_complete
        losses.extend({'source_id': row['source_id'], 'field': field}
                      for field in FIELDS if parent[field] and not child[field])
        if new_complete and not old_complete:
            gains.append(row['source_id'])
        for role in ('parent','candidate'):
            if not row[role]['artifact_present']:
                missing.append({'source_id': row['source_id'], 'role': role})
    retained, gain = not losses, bool(gains)
    return dict(retained=retained, gain=gain,
                eligible=proposal_valid and policy_changed and retained and gain,
                parent_complete=before, candidate_complete=after,
                denominator=len(panel), parent_observed_ceiling=before == len(panel),
                lost_fields=losses, gained_sources=gains, missing_artifacts=missing)


def replay_original(panel, *, proposal_valid, policy_changed):
    """Exactly the two-source observed retention + strict-gain rule, for replay."""
    _validate(panel, 2)
    return _measure(panel, proposal_valid, policy_changed)


def shadow_four_source_single(panel, *, proposal_valid, policy_changed):
    """Pending coverage-only shadow, for a future same-artifact comparison."""
    _validate(panel, 4)
    measurement = _measure(panel, proposal_valid, policy_changed)
    return dict(mode='shadow_only_pending_user_decision', shadow_eligible=measurement['eligible'],
                measurement=measurement, deployment_authorized=False)


def shadow_four_source_repeated(repeats, *, proposal_valid, policy_changed):
    """Pending design only. Never returns a deployment or modifies old decisions."""
    if len(repeats) != 2:
        raise ValueError('Pending design requires two complete repetitions')
    ids = [_validate(panel, 4) for panel in repeats]
    if ids[0][0] != ids[1][0]:
        raise ValueError('Both repetitions must use the same four physical sources')
    if ids[0][1] & ids[1][1]:
        raise ValueError('Cannot duplicate an observation to fabricate repetition')
    decisions = [_measure(panel, proposal_valid, policy_changed) for panel in repeats]
    return dict(mode='shadow_only_pending_user_decision',
                shadow_eligible=all(x['eligible'] for x in decisions),
                repetitions=decisions, deployment_authorized=False)


def next_policy(parent, candidate, recorded_acceptance):
    """Resolve an already recorded transition; this is not a new acceptance call."""
    if type(recorded_acceptance) is not bool:
        raise ValueError('Recorded acceptance must be a Boolean')
    return candidate if recorded_acceptance else parent
