"""Drive the setup page's real script against a minimal DOM."""

import json
import re
import shutil
import subprocess

import pytest

from codexapter.web import _APP, _HTML

DOM = r"""
const assert = require('node:assert/strict');
class Element {
  constructor(tag = 'div') { Object.assign(this, {tag, children: [], listeners: {}, dataset: {}, style: {}, attributes: {}, hidden: false, disabled: false, textContent: '', _value: ''}); this.classList = {toggle() {}}; }
  get options() { return this.children; }
  get value() { return this._value; }
  set value(value) { this._value = this.tag === 'select' && !this.children.some(o => o.value === String(value)) ? '' : String(value); }
  get selectedOptions() { return this.children.filter(o => o.value === this._value); }
  replaceChildren(...items) { this.children = items; if (this.tag === 'select') this._value = items[0]?.value ?? ''; }
  append(...items) { this.children.push(...items); }
  setAttribute(name, value) { this.attributes[name] = value; }
  querySelector() { return this.children.find(c => c.attributes['aria-selected'] === 'true') || null; }
  addEventListener(name, action) { this.listeners[name] = action; }
  focus() { document.activeElement = this; }
  fire(name) { return this.listeners[name]({preventDefault() {}}); }
}
class Option extends Element { constructor(text, value) { super('option'); this.textContent = text; this._value = value; } }
const elements = {};
for (const [, id, tag, hidden] of MARKUP) { elements[id] = new Element(tag); elements[id].hidden = hidden; }
elements.protocol.children = ['auto', 'responses', 'chat', 'messages'].map(v => new Option(v, v));
const document = {documentElement: new Element(), getElementById: id => elements[id], createElement: tag => new Element(tag), querySelector: () => new Element(), addEventListener(name, action) { this[name] = action; }};
const history = {replaceState() {}}, location = {pathname: '/'}, matchMedia = () => ({matches: false}), localStorage = {getItem() {}, setItem() {}}, confirm = () => true;
const window = {close() {}};
let server = {providers: [], defaults: {}}, sent = [], pending = {}, hold = false;
function fetch(path, options) {
  const body = options.body && JSON.parse(options.body);
  if (options.method !== 'GET') sent.push([path, body]);
  const reply = (data, ok = true) => ({ok, status: ok ? 200 : 400, json: async () => data});
  if (path.startsWith('/api/models')) {
    const id = body ? body.provider : decodeURIComponent(path.split('=')[1]);
    if (hold) return new Promise(done => { pending[(body ? 'refresh ' : 'load ') + id] = (data, ok) => done(reply(data, ok)); });
    return Promise.resolve(reply({models: []}));
  }
  return Promise.resolve(reply(structuredClone(server)));
}
const settle = () => new Promise(done => setTimeout(done, 5));
const rows = () => elements.modelList.children.map(row => row.children.length ? row.children[0].textContent : row.textContent);
"""

HELPERS = r"""
async function open(config) { server = config; await loadConfig(); await settle(); sent = []; }
async function choose(id) { elements.providerSelect.value = id; const done = elements.providerSelect.fire('change'); await settle(); return done; }
"""


def drive(checks):
    """Run ``checks`` after the page has loaded with no provider."""
    node = shutil.which("node")
    if not node:
        pytest.skip("Node is required for the setup page tests")
    markup = [
        ["", re.search(r'id="([^"]+)"', attributes)[1], tag, bool(re.search(r"\shidden\b", attributes))]
        for tag, attributes in re.findall(r"<(\w+)(\s[^>]*)>", _HTML.split("<script>")[0])
        if 'id="' in attributes
    ]
    script = re.search(r"<script>(.*?)</script>", _HTML, re.DOTALL)[1]
    source = (
        f"const MARKUP = {json.dumps(markup)};\n{DOM}\n(async () => {{ {script}\nawait settle();\n{HELPERS}{checks}\n"
    )
    source += "console.log('passed'); })().catch(error => { console.error(error); process.exitCode = 1; });"
    result = subprocess.run([node, "-"], input=source, encoding="utf-8", capture_output=True, timeout=20, check=False)
    assert result.returncode == 0 and result.stdout.strip() == "passed", result.stderr


def test_first_visit_opens_an_empty_form_and_saves_only_what_was_entered():
    drive(r"""
assert(!$('providerForm').hidden && $('modelPanel').hidden && $('addBtn').hidden);
$('baseUrl').value = ' https://api.openrouter.ai/api/v1 '; $('baseUrl').fire('input');
assert.equal($('displayName').value, 'OpenRouter');
$('apiKey').value = 'Bearer fake-key';
await $('providerForm').fire('submit');
assert.deepEqual(sent[0], ['/api/provider', {id: 'openrouter', display_name: 'OpenRouter', base_url: 'https://api.openrouter.ai/api/v1', api_key: 'fake-key', protocol: 'auto', auth_mode: 'auto'}]);
assert.equal($('apiKey').value, '');
""")


@pytest.mark.parametrize(
    ("address", "name"),
    [
        ("https://api.agentrouter.org/v1", "AgentRouter"),
        ("https://api.z.ai/api/paas/v4", "z.ai"),
        ("http://127.0.0.1:1234/v1", "Local"),
        ("http://[::1]:1234", "Local"),
        ("https://sub.omniai.cc", "Sub"),
        ("https://ai.example.com", "Example"),
        ("not an address", ""),
    ],
)
def test_the_name_comes_from_the_address(address, name):
    drive(f"assert.equal(nameFromAddress({json.dumps(address)}), {json.dumps(name)});")


def test_a_second_provider_on_the_same_host_never_replaces_the_first():
    drive(r"""
await open({providers: [{id: 'openrouter'}, {id: 'my-host'}], defaults: {}});
assert.deepEqual(identityFor('OpenRouter'), {id: 'openrouter_2', name: 'OpenRouter 2'});
assert.deepEqual(identityFor('My host'), {id: 'my_host_2', name: 'My host 2'});
assert.deepEqual(identityFor('Máy chủ'), {id: 'm_y_ch', name: 'Máy chủ'});
assert.equal(identityFor('模型').id, 'provider');
""")


def test_editing_keeps_the_settings_the_page_does_not_show():
    drive(r"""
const p = {id: 'one', display_name: 'One', base_url: 'https://one.test/v1', protocol: APP.native, execution_mode: 'direct', has_key: true,
  agent_models: {policy: 'inherit'}, model_limits: {context_window: 1000, max_output_tokens: 50}, gateway_runtime: {retry_attempts: 2}, gateway_limits: {}};
await open({providers: [p], defaults: {}});
$('editBtn').fire('click');
assert.match($('keptHint').textContent, /kept: gateway_runtime, model_limits, agent_models\.$/);
$('displayName').value = 'Renamed';
await $('providerForm').fire('submit');
assert.deepEqual(sent[0][1], {id: 'one', display_name: 'Renamed', base_url: p.base_url, api_key: '', protocol: APP.native});
// A new address is checked again from the start.
sent = []; $('editBtn').fire('click'); $('baseUrl').value = 'https://two.test/v1';
await $('providerForm').fire('submit');
assert.equal(sent[0][1].auth_mode, 'auto'); assert.equal(sent[0][1].execution_mode, 'gateway');
""")


def test_defaults_are_not_listed_as_kept_settings():
    drive(r"""
await open({providers: [{id: 'one', agent_models: {policy: 'selected'}, model_limits: {}}], defaults: {}});
$('editBtn').fire('click');
assert.equal($('keptHint').textContent, '');
""")


def test_models_that_cannot_chat_go_last_and_a_single_model_is_chosen():
    drive(r"""
await open({providers: [{id: 'one'}], defaults: {}});
showList({models: ['a-embedding-1', 'b-coder', 'c-tts', 'd-vision', 'imagine-5']});
assert.deepEqual(rows(), ['b-coder', 'd-vision', 'imagine-5', 'a-embedding-1', 'c-tts']);
assert.equal($('modelInput').value, '');
showList({models: ['only']});
assert.equal($('modelInput').value, 'only');
""")


def test_model_selection_follows_the_provider():
    drive(r"""
await open({providers: [{id: 'one', default_model: 'fallback'}, {id: 'two', default_model: 'two-model'}, {id: 'three'}], defaults: {provider: 'one', model: 'saved', [APP.effortKey]: 'high'}});
assert.equal($('modelInput').value, 'saved'); assert.equal($('effort').value, 'high');
$('editBtn').fire('click'); $('apiKey').value = 'unsaved';
await choose('two');
assert.equal($('modelInput').value, 'two-model'); assert($('providerForm').hidden); assert.equal($('apiKey').value, '');
await choose('three'); assert.equal($('modelInput').value, '');
await choose('one'); assert.equal($('modelInput').value, 'saved');
$('modelInput').value = 'typed-id';
await $('runBtn').fire('click');
const choice = {provider: 'one', model: 'typed-id', [APP.choiceKey]: 'high'};
assert.deepEqual(sent.slice(-2), [['/api/default', choice], ['/api/run', choice]]);
""")


@pytest.mark.parametrize("request_name", ["load", "refresh"])
@pytest.mark.parametrize("late_failure", ["false", "true"])
def test_a_late_model_list_cannot_replace_the_current_providers(request_name, late_failure):
    drive(
        f"const first = '{request_name}', fails = {late_failure};"
        + r"""
const provider = id => ({id, has_key: first === 'refresh'});
server = {providers: [provider('A'), provider('B')], defaults: {}};
hold = true; loadConfig(); await settle();
if (first === 'refresh') { pending['load A']({models: []}); await settle(); }
choose('B'); await settle();
pending['load B']({models: ['B-model']}); await settle();
pending[first + ' A'](fails ? {error: 'stale'} : {models: ['A-model']}, !fails); await settle();
assert.deepEqual(rows(), ['B-model']); assert(!$('catalogHint').textContent.includes('stale'));
"""
    )


def test_effort_stays_within_what_the_connection_carries():
    drive(r"""
const values = APP.efforts;
for (const protocol of ['responses', 'chat', 'messages']) for (const policy of ['auto', 'disabled', 'openrouter_disabled']) for (const saved of [...values, 'invalid']) {
  await open({providers: [{id: 'x', protocol, upstream_reasoning: policy}], defaults: {[APP.effortKey]: saved}});
  const off = policy !== 'auto', limited = protocol !== APP.native && ['xhigh', 'max'].includes(saved);
  assert.equal($('effort').value, off || saved === 'invalid' ? APP.effortDefault : limited ? 'high' : saved);
  assert.equal($('effort').disabled, off); assert.equal($('effortNow').textContent, off ? 'off' : EFFORTS[$('effort').value]);
}
""")


def test_only_plain_settings_are_on_the_page():
    fields = re.findall(r'<(?:input|select)\s[^>]*id="([^"]+)"', _HTML)
    assert fields == [
        *("providerSelect", "baseUrl", "apiKey", "displayName", "protocol"),
        *("modelInput", "effort"),
    ]
    assert not re.findall(r"__[A-Z]+__", _HTML.replace("__SESSION_TOKEN__", ""))
    assert _APP["command"] in _HTML


def test_a_page_whose_setup_has_stopped_says_how_to_start_it():
    drive(r"""
fetch = () => Promise.reject(new TypeError('Failed to fetch'));
await assert.rejects(api('/api/config'), new RegExp(`no longer running.*${APP.command} setup`));
""")
