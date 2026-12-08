"""Offline Railway inventory gate for KRAL; never deploys or reads secrets."""
import argparse
import json
import re

REPO = 'mehmetcerdik457-ctrl/Gpt-asistan'


def evaluate(environment, *, service_id, expected_environment_id, expected_sha, deployment):
    blockers = []
    if environment.get('environment', {}).get('id') != expected_environment_id:
        blockers.append('ENVIRONMENT_MISMATCH')
    if not re.fullmatch(r'[0-9a-f]{40}', expected_sha):
        blockers.append('INVALID_EXPECTED_SHA')
    if 'staged' not in environment:
        blockers.append('INVENTORY_INCOMPLETE')
    if environment.get('staged') is not None:
        blockers.append('PENDING_ENVIRONMENT_CHANGES')
    services = [s for s in environment.get('services', []) if s.get('id') == service_id]
    if len(services) != 1:
        blockers.append('SERVICE_NOT_FOUND')
    else:
        s = services[0]
        if s.get('state') != 'live':
            blockers.append('SERVICE_NOT_LIVE_CONFIGURATION')
        source = s.get('source') or {}
        if source.get('repo') != REPO or source.get('image') is not None:
            blockers.append('SOURCE_REPO_MISMATCH')
        if type(s.get('numReplicas')) is not int or s['numReplicas'] != 1:
            blockers.append('SINGLE_REPLICA_REQUIRED')
        mounts = [m.get('volumeId') for m in s.get('volumeMounts', []) if m.get('mountPath') == '/data']
        volumes = [v for v in environment.get('volumes', []) if v.get('id') in mounts and v.get('state') == 'live' and (v.get('mountedOn') or {}).get('serviceId') == service_id and (v.get('mountedOn') or {}).get('mountPath') == '/data']
        if len(mounts) != 1 or not mounts[0] or len(volumes) != 1:
            blockers.append('PERSISTENT_DATA_MOUNT_MISSING')
        latest = s.get('latestDeployment') or {}
        if latest.get('status') != 'SUCCESS' or deployment.get('status') != 'SUCCESS':
            blockers.append('DEPLOYMENT_NOT_SUCCESSFUL')
        if not latest.get('id') or latest.get('id') != deployment.get('id'):
            blockers.append('DEPLOYMENT_ID_MISMATCH')
        if deployment.get('environmentId') != expected_environment_id:
            blockers.append('DEPLOYMENT_ENVIRONMENT_MISMATCH')
        if deployment.get('serviceId') != service_id:
            blockers.append('DEPLOYMENT_SERVICE_MISMATCH')
        if (deployment.get('meta') or {}).get('commitHash') != expected_sha:
            blockers.append('DEPLOYMENT_SHA_MISMATCH')
    return {'blockers': blockers, 'configuration_match': not blockers,
            'production_acceptance': False, 'live_provider_verified': False}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--environment', required=True)
    p.add_argument('--deployment', required=True)
    p.add_argument('--service-id', required=True)
    p.add_argument('--expected-environment-id', required=True)
    p.add_argument('--expected-sha', required=True)
    a = p.parse_args()
    with open(a.environment, encoding='utf-8') as f:
        env = json.load(f)
    with open(a.deployment, encoding='utf-8') as f:
        dep = json.load(f)
    result = evaluate(env, service_id=a.service_id, expected_environment_id=a.expected_environment_id, expected_sha=a.expected_sha, deployment=dep)
    print(json.dumps(result, indent=2))
    return 0 if result['configuration_match'] else 2


if __name__ == '__main__':
    raise SystemExit(main())
