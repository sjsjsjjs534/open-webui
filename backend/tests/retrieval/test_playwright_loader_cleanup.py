import asyncio
import sys
import types

import pytest
from open_webui.retrieval.web.utils import SafePlaywrightURLLoader


class _Evaluator:
    def evaluate(self, page, browser, response):
        return 'loaded'

    async def evaluate_async(self, page, browser, response):
        return 'loaded'


class _SyncPage:
    def __init__(self, *, fail=False):
        self.fail = fail
        self.closed = False

    def route(self, *_args, **_kwargs):
        return None

    def goto(self, *_args, **_kwargs):
        if self.fail:
            raise RuntimeError('navigation failed')
        return object()

    def close(self):
        self.closed = True


class _SyncBrowser:
    def __init__(self, pages):
        self.pages = pages
        self.closed = False
        self._idx = 0

    def new_page(self):
        page = self.pages[self._idx]
        self._idx += 1
        return page

    def close(self):
        self.closed = True


class _AsyncPage:
    def __init__(self, *, fail=False):
        self.fail = fail
        self.closed = False

    async def route(self, *_args, **_kwargs):
        return None

    async def goto(self, *_args, **_kwargs):
        if self.fail:
            raise RuntimeError('navigation failed')
        return object()

    async def close(self):
        self.closed = True


class _AsyncBrowser:
    def __init__(self, pages):
        self.pages = pages
        self.closed = False
        self._idx = 0

    async def new_page(self):
        page = self.pages[self._idx]
        self._idx += 1
        return page

    async def close(self):
        self.closed = True


def _install_sync_playwright(monkeypatch, browser):
    package = types.ModuleType('playwright')
    package.__path__ = []

    class _Chromium:
        def launch(self, **_kwargs):
            return browser

    class _Context:
        def __enter__(self):
            return types.SimpleNamespace(chromium=_Chromium())

        def __exit__(self, *_exc):
            return False

    sync_api = types.ModuleType('playwright.sync_api')
    sync_api.sync_playwright = lambda: _Context()

    monkeypatch.setitem(sys.modules, 'playwright', package)
    monkeypatch.setitem(sys.modules, 'playwright.sync_api', sync_api)


def _install_async_playwright(monkeypatch, browser):
    package = types.ModuleType('playwright')
    package.__path__ = []

    class _Chromium:
        async def launch(self, **_kwargs):
            return browser

    class _Context:
        async def __aenter__(self):
            return types.SimpleNamespace(chromium=_Chromium())

        async def __aexit__(self, *_exc):
            return False

    async_api = types.ModuleType('playwright.async_api')
    async_api.async_playwright = lambda: _Context()

    monkeypatch.setitem(sys.modules, 'playwright', package)
    monkeypatch.setitem(sys.modules, 'playwright.async_api', async_api)


def test_lazy_load_closes_page_and_browser_when_navigation_fails(monkeypatch):
    import langchain_community.document_loaders.url_playwright as url_playwright

    page = _SyncPage(fail=True)
    browser = _SyncBrowser([page])
    _install_sync_playwright(monkeypatch, browser)
    monkeypatch.setattr(url_playwright, 'UnstructuredHtmlEvaluator', lambda *_args, **_kwargs: _Evaluator())

    loader = SafePlaywrightURLLoader(
        ['https://example.com'],
        continue_on_failure=False,
        verify_ssl=False,
    )

    with pytest.raises(RuntimeError, match='navigation failed'):
        list(loader.lazy_load())

    assert page.closed is True
    assert browser.closed is True


def test_alazy_load_closes_failed_page_and_continues(monkeypatch):
    import langchain_community.document_loaders.url_playwright as url_playwright

    first_page = _AsyncPage(fail=True)
    second_page = _AsyncPage()
    browser = _AsyncBrowser([first_page, second_page])
    _install_async_playwright(monkeypatch, browser)
    monkeypatch.setattr(url_playwright, 'UnstructuredHtmlEvaluator', lambda *_args, **_kwargs: _Evaluator())

    loader = SafePlaywrightURLLoader(
        ['https://example.com/fail', 'https://example.com/success'],
        continue_on_failure=True,
        verify_ssl=False,
    )

    async def collect_docs():
        return [doc async for doc in loader.alazy_load()]

    docs = asyncio.run(collect_docs())

    assert [doc.page_content for doc in docs] == ['loaded']
    assert first_page.closed is True
    assert second_page.closed is True
    assert browser.closed is True
