"""A second provider on the same host must never replace the first one."""

import re
import shutil
import subprocess

import pytest

from codexapter.web import _HTML


def test_same_host_gets_its_own_identity():
    node = shutil.which("node")
    if not node:
        pytest.skip("Node is required for the frontend regression harness")
    function = re.search(r"function uniqueIdentity\([^\n]+", _HTML).group(0)
    script = """
const assert=require('node:assert/strict');
const state={config:{providers:[]}};
FUNCTION
const same={name:'OpenRouter',id:'openrouter'};
assert.deepEqual(uniqueIdentity(same),same);
state.config.providers.push({id:'openrouter'});
assert.deepEqual(uniqueIdentity(same),{name:'OpenRouter 2',id:'openrouter_2'});
state.config.providers.push({id:'openrouter_2'});
assert.equal(uniqueIdentity(same).id,'openrouter_3');
""".replace("FUNCTION", function)
    result = subprocess.run([node, "-"], input=script, encoding="utf-8", capture_output=True, timeout=10, check=False)
    assert result.returncode == 0, result.stderr
