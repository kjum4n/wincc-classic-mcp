# WinCC Classic MCP 0.30.0 для Windows x64

[SSH, аудит WebUX, сценарии Runtime и контроль развёртывания](OPERATIONS.md)

Сервер работает локально через стандартные потоки ввода и вывода (stdio). Codex запускает его при подключении. Для MCP не нужны входящий порт, URL или служба Windows. Протоколы связи с оборудованием настраиваются отдельно.

## 1. Подготовьте компьютер

- Скачайте [WinCC-Classic-MCP-0.30.0-win-x64.zip](https://github.com/kjum4n/wincc-classic-mcp/releases/download/v0.30.0/WinCC-Classic-MCP-0.30.0-win-x64.zip) и [контрольную сумму](https://github.com/kjum4n/wincc-classic-mcp/releases/download/v0.30.0/SHA256SUMS.txt). Архивы Source code предназначены для разработчиков.
- Установите [.NET Runtime 10 x64](https://dotnet.microsoft.com/en-us/download/dotnet/10.0) и [CPython для Windows](https://www.python.org/downloads/windows/) с pip и venv. Проверена обычная 64-разрядная сборка Python 3.14. Установщик допускает 3.11 и новее при наличии совместимых пакетов. Для вспомогательных EXE требуется .NET Framework 4.x.
- Для редактирования используйте инженерную станцию с лицензированным WinCC Classic 8.0 или 8.1, Graphics Designer и библиотеками соответствующей версии. Для OPC DA нужны OPC Core Components и OpcRcw.Da.dll. В архив включены собранные адаптеры обеих версий. SDK ODK и компилятор для сборки этих адаптеров пользователю ZIP не нужны. Продукты, ключи и DLL Siemens в ZIP не входят.
- Устанавливайте под учётной записью пользователя Codex с правом записи в каталог установки. Не используйте общую папку с правом записи для других пользователей.

## 2. Установите сервер

Откройте PowerShell в папке с обоими скачанными файлами. Выполните блок целиком. Для повторной установки выберите новую пустую папку.

~~~powershell
$zip = '.\WinCC-Classic-MCP-0.30.0-win-x64.zip'
$dir = Join-Path $env:LOCALAPPDATA 'WinCC-Classic-MCP\0.30.0'
$expected = ((Get-Content .\SHA256SUMS.txt -First 1) -split '\s+')[0]
if ((Get-FileHash $zip -Algorithm SHA256).Hash -ne $expected) { throw 'SHA256 mismatch' }
if (Test-Path $dir) { throw 'Choose a new directory' }
Expand-Archive -LiteralPath $zip -DestinationPath $dir
Set-Location $dir
dotnet --list-runtimes
python --version
.\install.cmd
~~~

В списке .NET должна быть строка Microsoft.NETCore.App 10.x. Если команда python не найдена или запускает другую версию, укажите путь явно, например `.\install.cmd "C:\Python314\python.exe"`.

Сценарий проверяет выбор версии WinCC, создаёт локальную папку .venv, устанавливает пакеты из requirements.txt через pip, записывает путь интерпретатора в python-path.txt и опрашивает MCP. При первом запуске нужен доступ к PyPI или локальный комплект пакетов из раздела 3. Сценарий не меняет конфигурацию Codex, проекты, службы, DCOM и брандмауэр.

Признаки успеха — `PASS 10 routing cases`, `No broken requirements found` и `wincc-classic 0.30.0 - 94 tools (stdio OK)`. Самопроверка не требует запуска WinCC, не проверяет лицензию, работу Runtime или обмен с ПЛК.

## 3. Если на станции нет интернета

На компьютере с интернетом и такой же версией и разрядностью Python распакуйте ZIP и в его папке выполните

~~~powershell
python -m pip download --only-binary=:all: -r requirements.txt -d wheels
~~~

Перенесите всю папку wheels рядом с install.cmd на целевой компьютер **до** запуска установщика. Установите .NET и Python с локальных дистрибутивов. Запустите .\install.cmd. При наличии wheels установщик отключает обращения pip к индексам пакетов. Если набор неполный, дополните его или уберите папку wheels для сетевой установки. Для работы самого клиента Codex может требоваться сеть.

## 4. Подключите Codex

Выберите один способ. Если wincc_classic уже настроен, сохраните старый путь и замените его в существующей секции. Не добавляйте вторую секцию с тем же именем.

### Через командную строку Codex

~~~powershell
$exe = Join-Path $env:LOCALAPPDATA 'WinCC-Classic-MCP\0.30.0\WinCC.Mcp.exe'
codex mcp add wincc_classic -- "$exe"
codex mcp get wincc_classic
codex mcp list
~~~

### Через config.toml

Откройте пользовательский config.toml из настроек Codex. По умолчанию это %USERPROFILE%\.codex\config.toml, при заданном CODEX_HOME используйте файл в этом каталоге. Узнайте полный путь командой `(Resolve-Path .\WinCC.Mcp.exe).Path` в папке установки. Замените пример своим абсолютным путём, оставьте одинарные кавычки.

~~~toml
[mcp_servers.wincc_classic]
command = 'C:\Users\User\AppData\Local\WinCC-Classic-MCP\0.30.0\WinCC.Mcp.exe'
args = []
startup_timeout_sec = 30
tool_timeout_sec = 180
~~~

Перезапустите клиент Codex и создайте новый чат. [Документация Codex MCP](https://developers.openai.com/codex/mcp/).

### Другой клиент с поддержкой stdio

Для клиентов с полем mcpServers пример JSON выглядит так. Замените путь своим. В JSON обратные косые черты удваиваются.

~~~json
{
  "mcpServers": {
    "wincc_classic": {
      "command": "C:\\Users\\User\\AppData\\Local\\WinCC-Classic-MCP\\0.30.0\\WinCC.Mcp.exe",
      "args": []
    }
  }
}
~~~

## 5. Проверьте подключение

Начните с запроса в новом чате

> Через wincc_classic вызови wincc_environment и wincc_odk_status. Покажи обнаруженные версии, выбранный SDK и ошибки. Проекты не открывай и ничего не изменяй.

Для проверки файлов укажите путь к существующей отдельной копии

> Вызови wincc_inventory с project равным D:\WinCC-Test\Demo\Demo.mcp и extension равным .pdl. Выведи список экранов без изменений.

Проверяйте изменения на изолированной копии с резервной копией исходника. Сервер умеет редактировать проекты и передавать команды устройствам. Сама копия проекта может сохранять подключения к реальным устройствам. Не включайте автоматическое подтверждение всех вызовов. Профили ComAp в этом выпуске синтетические. Не применяйте их к реальному контроллеру.

## 6. Диагностика, обновление и удаление

| Симптом | Что проверить |
|---|---|
| EXE ожидает ввод в пустом окне | Это stdio. Закройте ручной запуск и подключите клиент. Для проверки используйте команды ниже. |
| Требуется .NET | Проверьте Microsoft.NETCore.App 10.x x64 через dotnet --list-runtimes. |
| Ошибка импорта Python | Выполните install.cmd с полным путём к Python x64. Проверьте доступность пакетов и папку wheels. После переноса установите заново в чистый каталог. |
| Codex не видит инструменты | Проверьте путь через codex mcp get wincc_classic, активный CODEX_HOME и перезапустите клиент. |
| MCP работает, но ODK не определён | Проверьте версию программ в C:\Program Files (x86)\Siemens\WinCC\bin и вывод wincc_odk_status. Смешанные версии 8.0 и 8.1 требуют исправления установки WinCC. |
| Ошибка COM или OPC DA | Проверьте регистрацию нужного компонента, разрядность и права учётной записи. Не копируйте DLL с другой версии WinCC. |
| missing_reference | Для wincc_designer_reference требуется собственный снимок GraphicsDesigner-8.1.csv рядом с EXE. Для запуска MCP он необязателен. |

Повторная проверка из каталога установки

~~~powershell
.\WinCC.Mcp.exe --test-router
.\.venv\Scripts\python.exe .\check_mcp.py
~~~

Для обновления распакуйте новый релиз отдельно, выполните установку и замените command в config.toml. Для отката верните прежний путь. Для удаления выполните `codex mcp remove wincc_classic` или удалите соответствующую секцию, закройте клиент и удалите только папку этой версии, предварительно сохранив свои файлы.

См. также [графику](graphics.md), [скрипты](global.md), [каналы и архивы](tag_management.md), [XML и библиотеки](library.md).
