import os
import sqlite3
import shutil
import pytest
import subprocess
import requests
from contextlib import closing

# Only run when Docker integration tests are explicitly enabled.
pytestmark = pytest.mark.skipif(
    os.getenv("TIDEAPI_TEST_DOCKER") != "1",
    reason=(
        "Docker integration tests not enabled. "
        "Set TIDEAPI_TEST_DOCKER=1 to enable them."
    )
)

COMPOSE = ["docker", "compose", "-p", "tideapi-test"]

@pytest.fixture(scope='session')
def docker_bundle_volume(tmp_path_factory):
    path = tmp_path_factory.mktemp('bundles')
    return path

@pytest.fixture(scope='session')
def docker_sqlite3_path(tmp_path_factory):
    path = tmp_path_factory.mktemp('sqlite3')
    return path

def create_env(bundle_dir, data_dir, backend: str):
    return {
        **os.environ,
        "TIDEAPI_STORE_BACKEND": backend,
        "TIDEAPI_INCLUDE_BUNDLE_DIR_WHEN_LOADING": "false",
        "TIDEAPI_HOST_BUNDLE_DIR": str(bundle_dir),
        "TIDEAPI_HOST_DATA_DIR": str(data_dir),
    }

def reset_deployment_state(docker_bundle_volume, docker_sqlite3_path, backend: str):

    subprocess.run([
        *COMPOSE, "stop", "tideapi"
    ], check=True)

    # reset PSQL state
    if backend == 'postgresql':
        subprocess.run([
            *COMPOSE, "exec", "-T",
            "postgres", "psql",
            "-U", "tideapi",
            "-d", "bundles",
            "-v", "ON_ERROR_STOP=1",
            "-c", "DELETE FROM tide.bundles;"
        ], check=True)
    elif backend == 'sqlite3':
        with closing(sqlite3.connect(docker_sqlite3_path / "bundles.db")) as conn:
            with conn:
                conn.execute("DELETE FROM bundles;")
    else:
        raise ValueError(f'Store backend must be [sqlite3, postgresql], not {backend}')

    for path in docker_bundle_volume.iterdir():
        if path.is_dir() and not path.is_symlink():
            shutil.rmtree(path)
        else:
            path.unlink()

    subprocess.run([
        *COMPOSE, "start",
        "--wait", "--wait-timeout", "60",
        "tideapi"
    ], env=create_env(docker_bundle_volume, docker_sqlite3_path, backend), check=True)

@pytest.fixture(scope="session", params=["sqlite3", "postgresql"])
def docker_deployment(docker_bundle_volume, docker_sqlite3_path, request):
    backend = request.param
    
    try:
        subprocess.run([
            *COMPOSE, 'up',
            "--build", "-d",
            "--wait", "--wait-timeout", "60"
        ], env=create_env(docker_bundle_volume, docker_sqlite3_path, backend), check=True)

        yield backend
    finally:
        subprocess.run(
            [*COMPOSE, "down", "-v"],
            check=True
        )

@pytest.fixture
def clean_deployment(docker_deployment, docker_bundle_volume, docker_sqlite3_path):
    reset_deployment_state(
        docker_bundle_volume,
        docker_sqlite3_path,
        docker_deployment
    )
    return docker_deployment

BASE_URL = "http://127.0.0.1:8000"

@pytest.fixture
def persisted_bundle(clean_deployment, docker_bundle_volume, sample_trace):
    sample_trace.to_bundle(
        path=docker_bundle_volume / "example.json"
    )

    response = requests.post(
        f"{BASE_URL}/register/bundle/example.json",
        timeout=5
    )

    assert response.status_code == 200
    assert response.json() == {"result": "example.json"}

    return "example.json"

@pytest.fixture
def loaded_bundle(persisted_bundle):
    response = requests.post(
        f"{BASE_URL}/register/trace/{persisted_bundle}",
        timeout=5
    )

    assert response.status_code == 200
    assert response.json() == {"result": persisted_bundle}

    return persisted_bundle

# TIDE TRACE ENDPOINTS

def test_trace_to_dict(loaded_bundle):
    response = requests.get(
        f"{BASE_URL}/traces/{loaded_bundle}",
        timeout=5
    )

    assert response.status_code == 200
    assert isinstance(response.json()["result"], dict)

    response = requests.get(
        f"{BASE_URL}/traces/unknown.json",
        timeout=5
    )

    assert response.status_code == 404
    assert response.json()["result"]["error"] == "APILookupError"

def test_investigate_ref(loaded_bundle, sample_ref):
    response = requests.get(
        f"{BASE_URL}/traces/{loaded_bundle}/ref",
        params={"ref": sample_ref},
        timeout=5
    )

    assert response.status_code == 200
    assert isinstance(response.json()["result"], dict)

    response = requests.get(
        f"{BASE_URL}/traces/{loaded_bundle}/ref",
        params={"ref": "unknown"},
        timeout=5
    )

    assert response.status_code == 404
    assert response.json()["result"]["error"] == "TraceLookupError"

def test_investigate_exec(loaded_bundle, sample_exec):
    response = requests.get(
        f"{BASE_URL}/traces/{loaded_bundle}/exec",
        params={"exec_seq_id": sample_exec},
        timeout=5
    )

    assert response.status_code == 200
    assert isinstance(response.json()["result"], dict)

    response = requests.get(
        f"{BASE_URL}/traces/{loaded_bundle}/exec",
        params={"exec_seq_id": 999999},
        timeout=5
    )

    assert response.status_code == 404
    assert response.json()["result"]["error"] == "TraceLookupError"

def test_investigate_actor(loaded_bundle, sample_actor):
    response = requests.get(
        f"{BASE_URL}/traces/{loaded_bundle}/actor",
        params={"actor": sample_actor},
        timeout=5
    )

    assert response.status_code == 200
    assert isinstance(response.json()["result"], dict)

    response = requests.get(
        f"{BASE_URL}/traces/{loaded_bundle}/actor",
        params={"actor": "unknown"},
        timeout=5
    )

    assert response.status_code == 404
    assert response.json()["result"]["error"] == "TraceLookupError"

# STORE ENDPOINTS

def test_persist_bundle(
    clean_deployment,
    docker_bundle_volume,
    tide_bundle,
    modified_tide_bundle
):
    example_bundle = docker_bundle_volume / "example.json"
    example_bundle.write_text(tide_bundle, encoding="utf-8")

    # Valid registration
    response = requests.post(
        f"{BASE_URL}/register/bundle/example.json",
        timeout=5
    )

    assert response.status_code == 200
    assert response.json() == {"result": "example.json"}

    # Duplicate registration
    response = requests.post(
        f"{BASE_URL}/register/bundle/example.json",
        timeout=5
    )

    assert response.status_code == 409
    assert response.json()["result"]["error"] == "AlreadyRegisteredError"

    # Unknown bundle
    response = requests.post(
        f"{BASE_URL}/register/bundle/unknown.json",
        timeout=5
    )

    assert response.status_code == 404
    assert response.json()["result"]["error"] == "APILookupError"

    # Invalid bundle name
    response = requests.post(
        f"{BASE_URL}/register/bundle/invalid",
        timeout=5
    )

    assert response.status_code == 400
    assert response.json()["result"]["error"] == "DataValidationError"

    # Invalid bundle
    (docker_bundle_volume / "invalid.json").write_text(
        "1234",
        encoding="utf-8"
    )

    response = requests.post(
        f"{BASE_URL}/register/bundle/invalid.json",
        timeout=5
    )

    assert response.status_code == 400
    assert response.json()["result"]["error"] == "DataValidationError"

    # Valid replacement
    example_bundle.write_text(
        modified_tide_bundle,
        encoding="utf-8"
    )

    response = requests.post(
        f"{BASE_URL}/register/bundle/example.json",
        params={"replace": True},
        timeout=5
    )

    assert response.status_code == 200
    assert response.json() == {"result": "example.json"}

    response = requests.get(
        f"{BASE_URL}/bundles",
        timeout=5
    )

    assert response.status_code == 200
    assert response.json() == {"result": ["example.json"]}

# API HELPER ENDPOINTS

def test_redirect_to_docs(clean_deployment):
    response = requests.get(
        f"{BASE_URL}/",
        allow_redirects=False,
        timeout=5
    )

    assert response.status_code == 307
    assert response.headers["location"] == "/docs"

def test_local_bundles(loaded_bundle, docker_bundle_volume):
    (docker_bundle_volume / "invalid.txt").write_text(
        "invalid",
        encoding="utf-8"
    )

    response = requests.get(
        f"{BASE_URL}/local/bundles",
        timeout=5
    )

    assert response.status_code == 200
    assert response.json() == {
        "result": [f"*{loaded_bundle}"]
    }

def test_loaded_traces(loaded_bundle):
    response = requests.get(
        f"{BASE_URL}/traces",
        timeout=5
    )

    assert response.status_code == 200
    assert response.json() == {"result": [loaded_bundle]}

def test_persisted_bundles(persisted_bundle):
    response = requests.get(
        f"{BASE_URL}/bundles",
        timeout=5
    )

    assert response.status_code == 200
    assert response.json() == {"result": [persisted_bundle]}

def test_load_trace(persisted_bundle):
    # Persisted but not yet loaded
    response = requests.get(
        f"{BASE_URL}/traces",
        timeout=5
    )

    assert response.status_code == 200
    assert response.json() == {"result": []}

    # Valid load
    response = requests.post(
        f"{BASE_URL}/register/trace/{persisted_bundle}",
        timeout=5
    )

    assert response.status_code == 200
    assert response.json() == {"result": persisted_bundle}

    # Duplicate load
    response = requests.post(
        f"{BASE_URL}/register/trace/{persisted_bundle}",
        timeout=5
    )

    assert response.status_code == 200
    assert response.json() == {"result": persisted_bundle}

    # Unknown bundle
    response = requests.post(
        f"{BASE_URL}/register/trace/unknown.json",
        timeout=5
    )

    assert response.status_code == 404
    assert response.json()["result"]["error"] == "APIStoreLookupError"

    # Only one trace loaded
    response = requests.get(
        f"{BASE_URL}/traces",
        timeout=5
    )

    assert response.status_code == 200
    assert response.json() == {"result": [persisted_bundle]}

def test_get_init_meta(clean_deployment):
    response = requests.get(
        f"{BASE_URL}/meta/init",
        timeout=5
    )

    assert response.status_code == 200
    assert response.json() == {
        "result": {
            "traces": {
                "registered": [],
                "failed": []
            }
        }
    }

def test_initialise_traces(persisted_bundle):
    response = requests.post(
        f"{BASE_URL}/initialise_traces",
        timeout=5
    )

    assert response.status_code == 200
    assert response.json() == {
        "result": {
            "registered": [persisted_bundle],
            "failed": []
        }
    }

    # Already loaded
    response = requests.post(
        f"{BASE_URL}/initialise_traces",
        timeout=5
    )

    assert response.status_code == 200
    assert response.json() == {
        "result": {
            "registered": [f"*{persisted_bundle}"],
            "failed": []
        }
    }
