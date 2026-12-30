# -*- coding: utf-8 -*-
from pathlib import Path
import threading

from ulauncher.api import Extension, Result, effects

from calculate_anything import logging
from calculate_anything.currency import CurrencyService
from calculate_anything.lang import LanguageService
from calculate_anything.preferences import Preferences
from calculate_anything.prefs_sync import PreferencesSync
from calculate_anything.query.handlers import (
    PercentagesQueryHandler,
    UnitsQueryHandler,
    CalculatorQueryHandler,
    TimeQueryHandler,
    Base10QueryHandler,
    Base16QueryHandler,
    Base2QueryHandler,
    Base8QueryHandler,
)
from calculate_anything.query.handlers import MultiHandler
from calculate_anything.time import TimezoneService
from calculate_anything.utils import safe_operation
from calculate_anything.utils.misc import images_dir


# See what I did for Ulauncher.
# You won't let use my own formatter, due to duplicate logs
logging.disable_stdout_handler()


# The extension id (and so the prefs filename) is the install directory
# name, so this works regardless of the installed extension id.
_EXT_ID = Path(__file__).parent.name
_PREFS_FILE = (
    Path.home()
    / ".config"
    / "ulauncher"
    / "ext_preferences"
    / "{}.json".format(_EXT_ID)
)
_sync = PreferencesSync(_PREFS_FILE)
_sync_lock = threading.Lock()


def _refresh_preferences(extension):
    with _sync_lock:
        prefs = _sync.apply_changes(lambda key: extension.preferences.get(key))
    extension.preferences.update(prefs)


def _apply_preferences(extension):
    prefs = extension.preferences
    preferences = Preferences()

    with safe_operation('Set language'):
        preferences.language.set('en_US')

    with safe_operation('Set default cities'):
        preferences.time.set_default_cities(
            prefs.get(
                'default_cities',
                'New York City US, London GB, Madrid ES, '
                'Vancouver CA, Athens GR',
            )
        )

    with safe_operation('Set units conversion mode'):
        preferences.units.set_conversion_mode(
            prefs.get('units_conversion_mode', 'normal')
        )

    with safe_operation('Set unit system'):
        preferences.units.set_unit_system(prefs.get('unit_system', 'us'))

    with safe_operation('Set currency provider protocol'):
        preferences.currency.set_currency_provider_protocol(
            prefs.get('currency_provider_protocol', 'http')
        )

    with safe_operation('Set currency providers'):
        preferences.currency.add_provider(
            prefs.get('currency_provider', 'fixerio'),
            prefs.get('api_key', ''),
        )

    with safe_operation('Set cache interval'):
        preferences.currency.set_cache_update_frequency(
            prefs.get('cache', '86400')
        )

    with safe_operation('Set default currencies'):
        preferences.currency.set_default_currencies(
            prefs.get('default_currencies', 'USD,EUR,GBP,CAD')
        )

    with safe_operation('Set trigonometry mode'):
        preferences.calculator.set_trig_mode(prefs.get('trig_mode', 'rad'))

    preferences.commit()
    # Record what startup applied, so a change saved before the first query
    # is still detected and applied by _refresh_preferences.
    _sync.capture_baseline()


class CalculateAnythingExtension(Extension):
    def __init__(self):
        super().__init__()
        _apply_preferences(self)

    def on_input(self, query_str, trigger_id):
        _refresh_preferences(self)
        query_nokw = query_str or ''
        query = query_nokw
        mode = 'calculator'
        if trigger_id == 'time_kw':
            query = TimeQueryHandler().keyword + query
            handlers = [TimeQueryHandler]
            mode = 'time'
        elif trigger_id == 'dec_kw':
            query = Base10QueryHandler().keyword + query
            handlers = [Base10QueryHandler]
            mode = 'dec'
        elif trigger_id == 'hex_kw':
            query = Base16QueryHandler().keyword + query
            handlers = [Base16QueryHandler]
            mode = 'hex'
        elif trigger_id == 'oct_kw':
            query = Base8QueryHandler().keyword + query
            handlers = [Base8QueryHandler]
            mode = 'oct'
        elif trigger_id == 'bin_kw':
            query = Base2QueryHandler().keyword + query
            handlers = [Base2QueryHandler]
            mode = 'bin'
        else:
            query = CalculatorQueryHandler().keyword + query
            handlers = [
                UnitsQueryHandler,
                CalculatorQueryHandler,
                PercentagesQueryHandler,
            ]

        items = []
        results = MultiHandler().handle(query, *handlers)
        for result in results:
            if result.clipboard is not None:
                actions = {'copy': {'name': 'Copy to clipboard'}}
            else:
                actions = {'close': {'name': 'Close'}}

            items.append(
                Result(
                    icon=result.icon or images_dir('icon.svg'),
                    name=result.name,
                    description=result.description,
                    highlightable=False,
                    actions=actions,
                    clipboard=result.clipboard,
                )
            )

        should_show_placeholder = (
            query_nokw.strip() == '' and len(items) == 0
        ) or (
            len(items) == 0
            and self.preferences.get('show_empty_placeholder', 'n') == 'y'
        )

        if should_show_placeholder:
            items.append(
                Result(
                    icon=images_dir('icon.svg'),
                    name=LanguageService().translate('no-result', 'misc'),
                    description=LanguageService().translate(
                        'no-result-{}-description'.format(mode), 'misc'
                    ),
                    highlightable=False,
                    actions={'close': {'name': 'Close'}},
                )
            )

        return items

    def on_result_activation(self, action_id, result):
        if action_id == 'copy' and result.get('clipboard') is not None:
            self.clipboard_store(result.clipboard)
        return effects.close_window()

    def on_preferences_update(
        self, _pref_id, _value, _previous_value
    ):
        # The file is saved before the event, so this applies a multi-field
        # save as one batch instead of racing per-field update threads.
        _refresh_preferences(self)

    def on_unload(self):
        TimezoneService().stop()
        CurrencyService().stop()


if __name__ == '__main__':
    CalculateAnythingExtension().run()
