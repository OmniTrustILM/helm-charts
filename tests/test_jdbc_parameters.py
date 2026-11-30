"""JDBC connection parameters on Core's and the scheduler's JDBC URL, and the migration URLs."""
import copy
import unittest

from helm_render import render, synthetic_values

BASE_URL = 'jdbc:postgresql://pg-bouncer-service:5432/testdb?characterEncoding=UTF-8'
MIGRATION_SUFFIX = '&logServerErrorDetail=false'
MIGRATION_ENV = {
    'core': ('SPRING_FLYWAY_URL', 'SPRING_FLYWAY_USER', 'SPRING_FLYWAY_PASSWORD'),
    'scheduler-service': ('SPRING_LIQUIBASE_URL', 'SPRING_LIQUIBASE_USER', 'SPRING_LIQUIBASE_PASSWORD'),
}


def container_env(objects, container_name):
    workload = next(obj for obj in objects if obj['kind'] == 'Deployment'
                    and obj['metadata']['name'] == container_name + '-deployment')
    container = next(c for c in workload['spec']['template']['spec']['containers'] if c['name'] == container_name)
    return {entry['name']: entry for entry in container.get('env', [])}


class JdbcParameters(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        values = synthetic_values('ilm')
        cls.default = render('ilm', values)
        with_params = copy.deepcopy(values)
        with_params['global']['database']['jdbcParameters'] = {'socketTimeout': 30, 'b': 'x y&z'}
        cls.with_params = render('ilm', with_params)

    def test_unset_renders_unchanged(self):
        for deployment, names in MIGRATION_ENV.items():
            env = container_env(self.default, deployment)
            self.assertEqual(env['JDBC_URL']['value'], BASE_URL, deployment)
            for name in names:
                self.assertNotIn(name, env, deployment)

    def test_parameters_sorted_and_escaped(self):
        for deployment in MIGRATION_ENV:
            env = container_env(self.with_params, deployment)
            self.assertEqual(env['JDBC_URL']['value'], BASE_URL + '&b=x+y%26z&socketTimeout=30', deployment)

    def test_migration_url_without_socket_timeout(self):
        for deployment, (url_env, _, _) in MIGRATION_ENV.items():
            env = container_env(self.with_params, deployment)
            self.assertEqual(env[url_env]['value'], BASE_URL + '&b=x+y%26z' + MIGRATION_SUFFIX + '&socketTimeout=0',
                             deployment)

    def test_migration_credentials_mirror_jdbc(self):
        for deployment, (_, user_env, pass_env) in MIGRATION_ENV.items():
            env = container_env(self.with_params, deployment)
            self.assertEqual(env[user_env]['valueFrom'], env['JDBC_USERNAME']['valueFrom'], deployment)
            self.assertEqual(env[pass_env]['valueFrom'], env['JDBC_PASSWORD']['valueFrom'], deployment)

    def test_standalone_scheduler_reads_its_own_database_values(self):
        values = synthetic_values('scheduler-service')
        values['global']['database']['pgBouncer'] = {'enabled': False}
        values['database'] = {'jdbcParameters': {'socketTimeout': '30'}}
        env = container_env(render('scheduler-service', values), 'scheduler-service')
        self.assertEqual(env['JDBC_URL']['value'],
                         'jdbc:postgresql://db.example.invalid:5432/testdb?characterEncoding=UTF-8&socketTimeout=30')
        self.assertIn('SPRING_LIQUIBASE_URL', env)

    def test_reserved_and_malformed_keys_are_refused(self):
        for key in ('password', 'User', 'sslpassword', 'host', 'PGHOST', 'dbname', 'logServerErrorDetail',
                    'password ', '1bad'):
            values = synthetic_values('ilm')
            values['global']['database']['jdbcParameters'] = {key: 'x'}
            with self.subTest(key=key), self.assertRaisesRegex(AssertionError, 'database.jdbcParameters'):
                render('ilm', values)

    def test_local_map_is_validated_when_global_is_set(self):
        values = synthetic_values('ilm')
        values['global']['database']['jdbcParameters'] = {'socketTimeout': '30'}
        values['database'] = {'jdbcParameters': {'password': 'x'}}
        with self.assertRaisesRegex(AssertionError, 'database.jdbcParameters'):
            render('ilm', values)

    def test_large_integer_renders_in_decimal(self):
        values = synthetic_values('ilm')
        values['global']['database']['jdbcParameters'] = {'receiveBufferSize': 1048576}
        env = container_env(render('ilm', values), 'core')
        self.assertEqual(env['JDBC_URL']['value'], BASE_URL + '&receiveBufferSize=1048576')


if __name__ == '__main__':
    unittest.main()
