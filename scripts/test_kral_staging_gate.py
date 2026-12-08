import unittest
from kral_staging_gate import evaluate

SHA = '0e38ffedc68baddb1b0b6453ada41acdfc9cda11'
REPO = 'mehmetcerdik457-ctrl/Gpt-asistan'

def candidate():
    return {'environment': {'id': 'staging-env'}, 'services': [{
        'id': 'kral', 'state': 'live', 'source': {'repo': REPO, 'image': None},
        'numReplicas': 1, 'latestDeployment': {'id': 'deploy', 'status': 'SUCCESS'},
        'volumeMounts': [{'mountPath': '/data', 'volumeId': 'vol'}]}],
        'volumes': [{'id': 'vol', 'state': 'live', 'mountedOn': {'serviceId': 'kral', 'mountPath': '/data'}}],
        'staged': None}

class StagingGateTests(unittest.TestCase):
    def check(self, env, **kwargs):
        args = dict(service_id='kral', expected_environment_id='staging-env', expected_sha=SHA,
                    deployment={'id': 'deploy', 'meta': {'commitHash': SHA}, 'status': 'SUCCESS'})
        args.update(kwargs)
        return evaluate(env, **args)

    def test_empty_staging_blocks(self):
        self.assertIn('SERVICE_NOT_FOUND', self.check({'environment': {'id': 'staging-env'}, 'services': []})['blockers'])
    def test_wrong_environment(self):
        self.assertIn('ENVIRONMENT_MISMATCH', self.check(candidate(), expected_environment_id='other')['blockers'])
    def test_wrong_source(self):
        e=candidate(); e['services'][0]['source']['repo']='other/repo'
        self.assertIn('SOURCE_REPO_MISMATCH', self.check(e)['blockers'])
    def test_volume_required(self):
        e=candidate(); e['volumes']=[]
        self.assertIn('PERSISTENT_DATA_MOUNT_MISSING', self.check(e)['blockers'])
    def test_pending_changes(self):
        e=candidate(); e['staged']={'status':'STAGED'}
        self.assertIn('PENDING_ENVIRONMENT_CHANGES', self.check(e)['blockers'])
    def test_deployment_sha_mismatch(self):
        self.assertIn('DEPLOYMENT_SHA_MISMATCH', self.check(candidate(), deployment={'id':'deploy','status':'SUCCESS','meta':{'commitHash':'a'*40}})['blockers'])
    def test_multiple_replicas_block_sqlite(self):
        e=candidate(); e['services'][0]['numReplicas']=2
        self.assertIn('SINGLE_REPLICA_REQUIRED', self.check(e)['blockers'])
    def test_good_configuration_not_production_acceptance(self):
        r=self.check(candidate()); self.assertEqual(r['blockers'], []); self.assertTrue(r['configuration_match']); self.assertFalse(r['production_acceptance']); self.assertFalse(r['live_provider_verified'])
    def test_failed_deployment(self):
        e=candidate(); e['services'][0]['latestDeployment']['status']='FAILED'
        self.assertIn('DEPLOYMENT_NOT_SUCCESSFUL', self.check(e)['blockers'])
    def test_stale_deployment(self):
        self.assertIn('DEPLOYMENT_ID_MISMATCH', self.check(candidate(), deployment={'id':'old','status':'SUCCESS','meta':{'commitHash':SHA}})['blockers'])
    def test_mount_other_service_blocks(self):
        e=candidate(); e['volumes'][0]['mountedOn']['serviceId']='other'
        self.assertIn('PERSISTENT_DATA_MOUNT_MISSING', self.check(e)['blockers'])
    def test_bad_sha(self):
        self.assertIn('INVALID_EXPECTED_SHA', self.check(candidate(), expected_sha='abc')['blockers'])

if __name__ == '__main__': unittest.main()
