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
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
git clone --depth=1 https://chromium.googlesource.com/chromium/tools/depot_tools.git depot_tools
export PATH="$PWD/depot_tools:$PATH"
mkdir checkout
(
  cd checkout
  gclient config --unmanaged https://chromium.googlesource.com/chromium/src.git
  gclient sync --no-history --revision src@feb46ee808abee961e9321277b70b55697d3f8ad
)
.venv/bin/python tools/overlay.py --src checkout/src
(
  cd checkout/src
  gn gen out/Rumium --args='is_debug=false is_component_build=true symbol_level=0 is_chrome_branded=false'
  autoninja -C out/Rumium chrome
)
```

На машине сборки нужен `git-lfs`: его использует зависимость Chromium LiteRT. Для Linux также установите системные зависимости по инструкции Chromium. Если checkout уже готов, пропустите клонирование и синхронизацию, повторно примените оверлей и запустите GN и Ninja. Сценарий обновляет файлы, в точности совпадающие с предыдущим оверлеем, и отказывается перезаписывать локальные правки.

При необходимости подайте сохранённую копию публичного PEM: `.venv/bin/python tools/overlay.py --src checkout/src --root-pem /path/to/root.pem`. При несовпадении отпечатка сборку не продолжать.

На Windows выполните те же шаги `gclient`, `gn`, `autoninja` в окружении из инструкции Chromium. Создайте окружение через `python -m venv .venv`, установите зависимости через `.venv\Scripts\python.exe -m pip install -r requirements.txt` и примените оверлей через `.venv\Scripts\python.exe tools\overlay.py --src checkout\src`. Для Android добавьте `target_os = ["android"]` в `.gclient` **до** `gclient sync`, установите зависимости по инструкции Chromium и используйте GN-аргументы `target_os="android" target_cpu="arm64" is_debug=false symbol_level=0 is_chrome_branded=false` и цель `chrome_public_apk`. Устанавливайте тестовый APK на отдельное устройство или тестовый профиль, учитывая штатный идентификатор пакета Chromium.

## Проверка собранного браузера

Запуск macOS из корня проекта:

```sh
checkout/src/out/Rumium/Rumium.app/Contents/MacOS/Rumium \
  --user-data-dir="$PWD/checkout/rumium-profile"
```

На Linux запускайте `checkout/src/out/Rumium/chrome`, на Windows — `checkout\src\out\Rumium\chrome.exe`, с выделенным `--user-data-dir`. В адресной строке откройте `rumium://trust/`. На Linux, если нужен пункт в меню приложений для сборки из исходников, создайте `~/.local/share/applications/rumium.desktop` с абсолютными путями до сборки и иконки:

```ini
[Desktop Entry]
Type=Application
Name=Rumium
Exec=/path/to/rumium/checkout/src/out/Rumium/chrome --user-data-dir=/path/to/rumium/checkout/rumium-profile --class=rumium
Icon=/path/to/rumium/checkout/src/chrome/app/theme/chromium/linux/product_logo_256.png
StartupWMClass=rumium
Categories=Network;WebBrowser;
```

1. Проверьте имя и иконку Rumium, затем откройте `rumium://trust/` и `rumium://version/`. На устройстве без системного корня Минцифры и без явного системного запрета на этот УЦ проверьте, что в новом профиле встроенный список выключен, а `https://sberbank.ru/` выдаёт исходную ошибку доверия. Если сайт сменил выдаваемую цепочку, выберите хост, который всё ещё использует этот корень.
2. Сохраните только `www.sberbank.ru`. Не закрывая браузер, обновите вкладку и проверьте TLS к `www.sberbank.ru` и `sberbank.ru` отдельно, учитывая HTTP-редиректы. Проверьте сайт с общедоверенным сертификатом и тот же разрешённый хост в инкогнито.
3. Экспортируйте настройки, импортируйте их в чистом профиле. До нажатия «Сохранить» состояние должно остаться прежним. Повторите с отменой, ошибочным JSON и маской `*.sberbank.ru`.
4. Включите встроенный список, проверьте запланированные имена. Затем отключите его, очистите список пользователя и сделайте новое обращение к сайту в том же браузере. Убедитесь, что снова возникает ошибка доверия, в том числе после установленных ранее соединений HTTP/2 или HTTP/3.
5. Перед публичным выпуском добавьте контролируемые браузерные тесты с тестовым CA для просроченной цепочки, несовпадающего имени и TLS-сертификата с двумя SAN (HTTP/2 и HTTP/3). Проверка `tools/test.py` покрывает логику имени и coalescing, а не весь сетевой стек Chromium.

## Пробная сборка для iPhone

Конфигурация устройства, упаковка IPA для iLoader и статус физических испытаний описаны в [инструкции для iOS](docs/ios-sideload-audit.md).
