"""The database socket timeout on Core's and the scheduler's JDBC URL, and their migration URLs."""
import copy
import unittest

from helm_render import render, synthetic_values

BASE_URL = 'jdbc:postgresql://pg-bouncer-service:5432/testdb?characterEncoding=UTF-8'
MIGRATION_URL = BASE_URL + '&logServerErrorDetail=false&socketTimeout=0'
MIGRATION_ENV = {
    'core': ('SPRING_FLYWAY_URL', 'SPRING_FLYWAY_USER', 'SPRING_FLYWAY_PASSWORD'),
    'scheduler-service': ('SPRING_LIQUIBASE_URL', 'SPRING_LIQUIBASE_USER', 'SPRING_LIQUIBASE_PASSWORD'),
}


def container_env(objects, container_name):
    workload = next(obj for obj in objects if obj['kind'] == 'Deployment'
                    and obj['metadata']['name'] == container_name + '-deployment')
    container = next(c for c in workload['spec']['template']['spec']['containers'] if c['name'] == container_name)
    return {entry['name']: entry for entry in container.get('env', [])}


class DatabaseSocketTimeout(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        values = synthetic_values('ilm')
        cls.default = render('ilm', values)
        with_timeout = copy.deepcopy(values)
        with_timeout['global']['database']['socketTimeoutSeconds'] = 30
        cls.with_timeout = render('ilm', with_timeout)

    def test_unset_renders_unchanged(self):
        for deployment, names in MIGRATION_ENV.items():
            env = container_env(self.default, deployment)
            self.assertEqual(env['JDBC_URL']['value'], BASE_URL, deployment)
            for name in names:
                self.assertNotIn(name, env, deployment)

    def test_timeout_on_the_connection_url(self):
        for deployment in MIGRATION_ENV:
            env = container_env(self.with_timeout, deployment)
            self.assertEqual(env['JDBC_URL']['value'], BASE_URL + '&socketTimeout=30', deployment)

    def test_migration_url_without_the_timeout(self):
        for deployment, (url_env, _, _) in MIGRATION_ENV.items():
            env = container_env(self.with_timeout, deployment)
            self.assertEqual(env[url_env]['value'], MIGRATION_URL, deployment)

    def test_migration_credentials_mirror_jdbc(self):
        for deployment, (_, user_env, pass_env) in MIGRATION_ENV.items():
            env = container_env(self.with_timeout, deployment)
            self.assertEqual(env[user_env]['valueFrom'], env['JDBC_USERNAME']['valueFrom'], deployment)
            self.assertEqual(env[pass_env]['valueFrom'], env['JDBC_PASSWORD']['valueFrom'], deployment)

    def test_standalone_scheduler_reads_its_own_database_values(self):
        values = synthetic_values('scheduler-service')
        values['global']['database']['pgBouncer'] = {'enabled': False}
        values['database'] = {'socketTimeoutSeconds': '45'}
        env = container_env(render('scheduler-service', values), 'scheduler-service')
        self.assertEqual(env['JDBC_URL']['value'],
                         'jdbc:postgresql://db.example.invalid:5432/testdb?characterEncoding=UTF-8&socketTimeout=45')
        self.assertIn('SPRING_LIQUIBASE_URL', env)

    def test_invalid_values_are_refused(self):
        for value in ('-1', 'abc', 1.5, 0, '0', False, 86401):
            values = synthetic_values('ilm')
            values['global']['database']['socketTimeoutSeconds'] = value
            with self.subTest(value=value), self.assertRaisesRegex(AssertionError, 'socketTimeoutSeconds'):
                render('ilm', values)


if __name__ == '__main__':
    unittest.main()
