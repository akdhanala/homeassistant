import pytest
from overture_files import OvertureFiles


@pytest.fixture
def overture_files(tmp_path):
    return OvertureFiles(tmp_path / "overture")
