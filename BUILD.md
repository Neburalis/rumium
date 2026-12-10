# Сборка и проверка

Используйте отдельные копии исходников и профиля. Chromium большой; перед полной загрузкой проверьте доступное место на диске. Необходимые версии платформенных SDK указывает закреплённая версия Chromium.

| Цель | Инструкция Chromium | Цель Ninja |
| --- | --- | --- |
| macOS | [mac_build_instructions.md](https://chromium.googlesource.com/chromium/src/+/feb46ee808abee961e9321277b70b55697d3f8ad/docs/mac_build_instructions.md), полный Xcode | `chrome` |
| Linux | [linux/build_instructions.md](https://chromium.googlesource.com/chromium/src/+/feb46ee808abee961e9321277b70b55697d3f8ad/docs/linux/build_instructions.md) | `chrome` |
| Windows | [windows_build_instructions.md](https://chromium.googlesource.com/chromium/src/+/feb46ee808abee961e9321277b70b55697d3f8ad/docs/windows_build_instructions.md), Visual Studio/C++ SDK | `chrome` |
| Android | [android_build_instructions.md](https://chromium.googlesource.com/chromium/src/+/feb46ee808abee961e9321277b70b55697d3f8ad/docs/android_build_instructions.md), сборка на Linux | `chrome_public_apk` |

## macOS и Linux

Из корня Rumium:

```sh
git clone --depth=1 https://chromium.googlesource.com/chromium/tools/depot_tools.git depot_tools
export PATH="$PWD/depot_tools:$PATH"
mkdir checkout
(
  cd checkout
  gclient config --unmanaged https://chromium.googlesource.com/chromium/src.git
  gclient sync --no-history --revision src@feb46ee808abee961e9321277b70b55697d3f8ad
)
python3 tools/overlay.py --src checkout/src
(
  cd checkout/src
  gn gen out/Rumium --args='is_debug=false is_component_build=true symbol_level=0 is_chrome_branded=false'
  autoninja -C out/Rumium chrome
)
```

При необходимости подайте сохранённую копию публичного PEM: `python3 tools/overlay.py --src checkout/src --root-pem /path/to/root.pem`. При несовпадении отпечатка сборку не продолжать. Сценарий не перезаписывает локальные изменения в затронутых файлах.

На Windows выполните те же шаги `gclient`, `gn`, `autoninja` в окружении из инструкции Chromium и примените оверлей командой `python tools/overlay.py --src checkout/src`. Для Android добавьте `target_os = ["android"]` в `.gclient` **до** `gclient sync`, установите зависимости по инструкции Chromium и используйте GN-аргументы `target_os="android" target_cpu="arm64" is_debug=false symbol_level=0 is_chrome_branded=false` и цель `chrome_public_apk`. Устанавливайте тестовый APK на отдельное устройство или тестовый профиль, учитывая штатный идентификатор пакета Chromium.

## Проверка собранного браузера

Запуск macOS из корня проекта:

```sh
checkout/src/out/Rumium/Chromium.app/Contents/MacOS/Chromium \
  --user-data-dir="$PWD/checkout/rumium-profile" 'chrome://rumium/'
```

На Linux запускайте `checkout/src/out/Rumium/chrome`, на Windows — `checkout\src\out\Rumium\chrome.exe`, с выделенным `--user-data-dir`. На Android откройте `chrome://rumium/` из адресной строки тестовой сборки.

1. На устройстве без системного корня Минцифры проверьте, что в новом профиле встроенный список выключен, а `https://sberbank.ru/` выдаёт исходную ошибку доверия. Если сайт сменил выдаваемую цепочку, выберите хост, который всё ещё использует этот корень.
2. Сохраните только `www.sberbank.ru`, полностью перезапустите браузер. Проверьте TLS к `www.sberbank.ru` и `sberbank.ru` отдельно, учитывая HTTP-редиректы. Проверьте сайт с общедоверенным сертификатом и тот же разрешённый хост в инкогнито.
3. Экспортируйте настройки, импортируйте их в чистом профиле. До нажатия «Сохранить» состояние должно остаться прежним. Повторите с отменой, ошибочным JSON и маской `*.sberbank.ru`.
4. Включите встроенный список, перезапустите и проверьте запланированные имена. Затем отключите его, очистите список пользователя, полностью перезапустите и убедитесь, что доверие убрано.
5. Перед публичным выпуском добавьте контролируемые браузерные тесты с тестовым CA для просроченной цепочки, несовпадающего имени и TLS-сертификата с двумя SAN (HTTP/2 и HTTP/3). Проверка `tools/test.py` покрывает логику имени и coalescing, а не весь сетевой стек Chromium.

## Пробная сборка для iPhone

Конфигурация устройства, упаковка IPA для iLoader и статус физических испытаний описаны в [инструкции для iOS](docs/ios-sideload-audit.md).
