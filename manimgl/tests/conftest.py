import pytest

from cmv_manimgl.export import Settings, manimlib

# ManimGL takes its resolution as it is first imported: every test runs at this one
SIZE = dict(width=320, height=180, fps=10)
manimlib(**SIZE)


@pytest.fixture
def settings():
    def make(form: str) -> Settings:
        return Settings(form=form, **SIZE)

    return make
