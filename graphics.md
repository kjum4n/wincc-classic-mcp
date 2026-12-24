# Graphics Designer через MCP 0.20.0

Работайте на локальной копии wincc_clone_project, открытой через wincc_open_lab. Runtime должен быть выключен. Закройте вручную открытые окна Designer. Нужен установленный Graphics Designer с COM, Python 3.11+ с pywin32 и Pillow. Запускайте операции последовательно.

* wincc_graphics_read принимает project (полный путь к MCP копии), screen (имя PDL без пути), filter, offset для страниц по 100 объектов. Укажите name для свойств, динамики и событий одного объекта.
* wincc_graphics_edit принимает project, screen, operations. Для копирования экрана укажите source и новое имя screen. Без expectedHash выполняется пробное сохранение с повторным чтением вне GraCS. Для применения повторите запрос с expectedHash из поля before предварительного ответа. Для нового пустого экрана это NEW. Существующий экран сохраняется в резервной копии.
* wincc_graphics_restore принимает project, screen, backupId и after из ответа на запись существующего экрана. При несовпадении текущего хеша операция отклоняется. Создание нового экрана не имеет backupId.
* wincc_graphics_export принимает project, screen и возвращает пути EMF и PNG в каталоге сеанса. Значения на картинке проектные.
* Для read, edit и export укажите lcid=1049 для русского языка. По умолчанию используется текущий язык данных.

## Пример operations для нового экрана
~~~json
[
 {"op":"add","name":"Caption","type":"HMIStaticText","values":{"Text":"Вход AI48","Left":20,"Top":30,"Width":160,"Height":40}},
 {"op":"add","name":"Value","type":"HMIIOField","values":{"Left":200,"Top":30,"Width":120,"Height":40}},
 {"op":"bind","name":"Value","property":"OutputValue","tag":"AI48","cycle":4},
 {"op":"arrange","names":["Caption","Value"],"command":"AlignTop"}
]
~~~

## Поля операций

~~~text
add name type values
set name values
screen values
rename name to
delete name
duplicate name to values
group name names
ungroup name
move names dx dy
arrange names command
points name points
layer number label
translation name field lcid text
bind name property tag indirect cycle
unbind name property
expression name property code
dynamicScript name property language code trigger
script name event language code
unlink name event
link name event source destination
~~~

names — массив имён, points — пары координат [[30,10],[70,10],[70,65]]. values — словарь простых свойств WinCC, например Left, Top, Width, Height, ForeColor, BackColor, FontName, FontSize, Layer. Цвет равен R + 256×G + 65536×B. Часть свойств доступна только для чтения. Для translation используйте Text или ToolTipText.

Типы add по списку адаптера — HMIRectangle HMIRoundRectangle HMIEllipse HMICircle HMILine HMIPolyLine HMIPolygon HMIStaticText HMIButton HMIIOField HMIPictureWindow HMIBarGraph HMIGraphicObject HMICheckBox HMISlider HMITextList HMICircularArc. Доступность зависит от установки.

Команды arrange — AlignBottom AlignTop AlignRight AlignLeft CenterHorizontally CenterVertically EvenlySpaceHorizontally EvenlySpaceVertically SameHeight SameWidth SameWidthAndHeight BringToFront SendToBack ForwardOneLevel BackwardOneLevel FlipHorizontally FlipVertically.

Для bind необязательны indirect (по умолчанию false) и cycle (код WinCC). Для скрипта укажите language равным vbs или c. Примеры отдельных операций
~~~json
[
 {"op":"expression","name":"Caption","property":"Visible","code":"'AI48' > 1"},
 {"op":"dynamicScript","name":"Value","property":"Visible","language":"vbs","code":"Visible = True","trigger":{"type":2,"cycle":3}},
 {"op":"link","name":"Value","event":"OnClick","source":{"type":0,"object":"1"},"destination":{"type":1,"object":"Caption","property":"Visible"}}
]
~~~
Проверка сохранения не включает компиляцию, запуск кода и связь с ПЛК. Перед заменой динамики или события проверьте исходное содержимое через read. После работы закройте копию через wincc_close_lab.

## Дополнения 0.8.0

wincc_graphics_check(project, screen, name="", recompile=false) проверяет Compiled у C и VBScript в свойствах и событиях, а также CheckSyntax динамических выражений. Без name обходит экран, объекты и вложенные группы. При recompile=true повторно присваивает SourceCode на временной копии и возвращает previousCompiled, compiled, prototype. При checked=0 проверяемого кода нет. Это не проверка Global Script или исполнения в Runtime. При ошибке C Designer иногда отдаёт только Compiled=False. Запись нового скрипта с таким результатом блокируется. Для проверки пакета до записи опустите expectedHash.

Операция activeX принимает name, progId и необязательные values. Поддерживаются зарегистрированные 32-разрядные Siemens XGAUGE.XGaugeCtrl.1, DACLOCK.DaclockCtrl.1, SLIDER.SliderCtrl.1, PBUTTON.PbuttonCtrl.1 с проверкой CLSID и пути OCX. Для чтения используйте graphics_read с name. Изменяйте скалярные свойства через set, динамические через bind, expression или dynamicScript. Загружайте только доверенные PDL, поскольку сам Designer открывает встроенные элементы управления.

~~~json
[
 {"op":"activeX","name":"Meter","progId":"XGAUGE.XGaugeCtrl.1","values":{"Left":40,"Top":100,"Width":320,"Height":320,"Caption":"AI48"}},
 {"op":"bind","name":"Meter","property":"Value","tag":"AI48","cycle":4},
 {"op":"add","name":"Band","type":"HMIRectangle"},
 {"op":"expression","name":"Band","property":"BackColor","code":"'AI48'","result":{"mode":"analog","ranges":[{"to":40,"value":8104011},{"to":80,"value":42751}],"otherwise":3421422}}
]
~~~

Пороги analog задаются по возрастанию. Для двух исходов используйте result={"mode":"bool","positive":255,"negative":65280} и код "'AI48' > 80" либо "('AI48' & 4) != 0" для бита 2. Нативный режим BitResultInfo на испытанном 8.0 сбрасывался после сохранения. Для прямого результата задайте {"mode":"direct"}. Для существующей динамики перед заменой явно добавьте unbind. Тест test_advanced.py запускайте на открытой копии DemoProject, передав путь к файлу проекта. Он создаёт отдельный экран и проверяет отказ в записи при ошибках.



## Дополнения 0.9.0

Добавлены CCAxAlarmControl.AxAlarmControl.1, CCAxBarChartControl.AxBarChartControl.1, CCAxFunctionTrendControl.AxFunctionTrendControl.1, CCAxOnlineTableControl.AxOnlineTableControl.1 и CCAxOnlineTrendControl.AxOnlineTrendControl.1. Проверены создание, повторное чтение и геометрия всех пяти. Для OnlineTrend проверена смена Caption и откат. Внутренние коллекции перьев, рядов, архивных подключений и фильтров не настраиваются этим интерфейсом.
## 0.10.0 • Архивные ряды и фильтры

Вызов wincc_archive_tags(project) возвращает archive, tag и source. Нужен локальный SQL Server WINCC и Microsoft sqlcmd из ODBC Tools. Вход через Windows. Выполняются только SELECT, база определяется по совпадению пути основного MDF с открытой копией. Запросы проверены на структуре WinCC 8.0 и SQL Server 2019. Схема и папки архивов не изменяются.

У wincc_graphics_read при передаче name появляется series. Для wincc_graphics_edit доступны следующие операции
~~~json
[
 {"op":"series","name":"OnlineTrend","index":0,"title":"Motor1","archive":"过程值归档","tag":"A1颚破电流_r","values":{"Color":8484096,"LineWidth":2}},
 {"op":"series","name":"OnlineTrend","action":"add","title":"Motor2","archive":"过程值归档","tag":"A2颚破电流_r"},
 {"op":"series","name":"OnlineTable","index":0,"title":"Motor1","archive":"过程值归档","tag":"A1颚破电流_r"},
 {"op":"series","name":"BarChart","index":0,"title":"Motor1","archive":"过程值归档","tag":"A1颚破电流_r"},
 {"op":"series","name":"FunctionTrend","index":0,"title":"Motor1","archive":"过程值归档","tag":"A1颚破电流_r","yTag":"A1电压_r"},
 {"op":"alarmFilter","name":"Alarm","scope":"fixed","min":1},
 {"op":"alarmFilter","name":"Alarm","scope":"user","max":100,"start":"2024-01-01 00:00:00"}
]
~~~

Индексация с нуля. Для нового ряда укажите action=add и title. Для удаления укажите action=remove и index, последний ряд удалять нельзя. По умолчанию обновляется существующий ряд. Без archive при заданном tag выбирается онлайн-провайдер. Для архивного подключения проверяется существование пары архив и тег. Для XY задайте tag и yTag одного архива. В values поддержаны Visible, Color, Label, LineWidth и LineStyle, у таблицы только Visible.

Фильтр fixed использует DefaultMsgFilterSQL, user использует MsgFilterSQL. Можно объединить min, max по MSGNR и start, end по DATETIME. Для сброса одного фильтра укажите его scope и clear=true. Проверьте выборку в Runtime до применения на объекте. Тесты подтверждают сохранение настроек и чтение из PDL без запуска Runtime.




## SVG и анимация 0.17.0

wincc_graphics_edit принимает две дополнительные операции. Для нового экрана передайте screen с расширением .pdl, сначала без expectedHash, после проверки с expectedHash="NEW". Пример массива operations

~~~json
[
 {"op":"svg","name":"Pump","svg":"<svg width='200' height='90'><rect id='Mark' x='10' y='12' width='24' height='14' fill='#49ddc1'/></svg>","x":10,"y":30,"scale":1},
 {"op":"animate","name":"Pump_Mark","mode":"moveX","tag":"McpRead","start":20,"step":8,"span":160,"cycle":1}
]
~~~

SVG передавайте разметкой. Группы раскрываются в объекты с именами prefix_id или prefix_номер. Поддерживаются rect, circle, ellipse, polygon, polyline, line, одиночный контур path, преобразования групп, непрозрачная заливка и обводка. Кривые разбиваются на отрезки, координаты округляются. Ширина линии минимум 1 пиксель, у фигур без обводки граница совпадает по цвету с заливкой. Сложные стили, текст, градиенты, маски, контуры с отверстиями, прозрачность, изображения, ссылки, скрипты и встроенные SVG-анимации не поддерживаются. До 100 операций после раскрытия, до 499 вершин. Проверяйте экспорт перед применением.

animate создаёт VBS-динамику свойства по числовому тегу. cycle задаёт код цикла WinCC. Периодические режимы moveX, moveY, rotate и blink используют start плюс остаток от деления значения тега, умноженного на step, на span. По умолчанию start=0, step=1. Для вращения span=360, для мигания 2, для движения 100. Для полигона или ломаной параметр pivot=[x,y] записывает ReferenceRotationLeft и ReferenceRotationTop. width, height и fill без span ограничивают результат допустимым диапазоном, с явным span повторяют цикл. Повторное назначение динамики требует unbind. Для движения требуется изменяющийся тег. После записи примените wincc_graphics_check.

В wincc_runtime_observe передайте имя активного экрана без расширения и objects со списком до 20 имён. В samples[].objects возвращаются доступные свойства, включая Left, Top, Width, Height, RotationAngle, Visible, FillingIndex. Снимки тегов и свойств не атомарны. Для сборки сохраните svg_lib со сторонними библиотеками svgelements 1.9.6 и defusedxml 0.7.1 и их лицензиями.

## Библиотека оборудования 0.20.0

Операция equipment в wincc_graphics_edit создаёт отдельные редактируемые примитивы и VBS-динамику. Для каждого экземпляра задайте уникальный name латиницей. Координаты x,y задают начало локальной системы в пикселях. scale от 0.25 до 10, color в формате #RRGGBB. cycle задаёт код опроса WinCC (1–15). Все теги читаются без записи.

| kind | Управление | Имена частей |
|---|---|---|
| pump | Угол в градусах равен tag × step по модулю 360, по умолчанию шаг 30 | _Rotor, _Hub, _Casing |
| fan | Как у насоса, шаг 20 | _Rotor, _Hub, _Ring |
| valve | Положение tag × step ограничивается 0–100 %, шаг 1 | _Gate, _Stem, _Seat_1, _Seat_2 |
| conveyor | Три груза с шагом перемещения 16, период 240 локальных пикселей | _Load0 … _Load2 |
| pipe | Три маркера по длине маршрута, шаг 18. points содержит 2–32 пары целых локальных координат | _Flow0 … _Flow2, _Bore, _Shell |

Для движения задайте в tag имя изменяющегося числового тега фазы, например счётчика. Отрицательный step меняет направление вращения или движения. Необязательный runTag при нуле возвращает механизм в начальную фазу. При включении он принимает текущую фазу. Для задвижки обычно достаточно тега процента открытия. Управления ПЛК в шаблонах нет.

~~~json
[
 {"op":"equipment","kind":"pump","name":"P01","x":20,"y":20,"tag":"McpRead","runTag":"McpPulse","step":30},
 {"op":"equipment","kind":"pipe","name":"T01","x":200,"y":20,"points":[[0,32],[150,32],[150,120],[320,120]],"tag":"McpRead"}
]
~~~

Сначала запросите предпросмотр без expectedHash. После раскрытия пакета допускается до 100 операций. Узлы создаются по отдельности. Для изменения динамики существующего узла используйте unbind и dynamicScript. Готовый массив для пустого экрана находится в Equipment19.json. Для проверки в wincc_runtime_observe укажите активный экран Equipment19 и objects, например ["P01_Rotor","V01_Gate","T01_Flow0"].

### Дополнения SVG

Поддержаны локальные defs и use с href="#id" или xlink:href, смещениями x/y и преобразованиями. Для повторяемых элементов указывайте уникальные id. Имена формируются из префикса, имени экземпляра и id примитива. Составные path из отдельных непересекающихся подконтуров с неперекрывающимися ограничивающими прямоугольниками раскрываются в несколько объектов. Отверстия, внешние ссылки и циклические ссылки не поддерживаются.

## Состояния и экземпляры 0.20.0

`wincc_graphics_edit` принимает следующие операции. Сначала запросите предпросмотр, затем передайте его before в expectedHash. Все ресурсы берутся из GraCS открытой лабораторной копии. Редактирование требует остановленного Runtime.

```json
[
  {"op":"equipment","name":"Pump1","kind":"pump","tag":"AngleCounter","stateTag":"StatusWord","x":20,"y":40},
  {"op":"status","name":"Line1","stateTag":"OtherWord","x":370,"y":40,"masks":{"run":1,"fault":2,"blocked":4,"remote":8}}
]
```

Работа и останов определяются битом run. remote переключает местное и дистанционное управление. Авария и блокировка подсвечиваются независимо. Допустимы четыре различные степени двойки от 1 до 32768. При отсутствии бита качества 128 текст меняется на «НЕТ ДАННЫХ». Отдельные динамические свойства обновляются циклически, снимок при переключении может включать значения разных циклов. Это индикация, команды оборудованию отсутствуют.

Панель размером 279 × 76 начинается на y + 160 × scale у equipment, у status она начинается на y. Для длинной вертикальной трубы задавайте status отдельно. Для смены источника уже созданной панели передайте status с тем же name, новым stateTag и update=true. Это заменяет динамику восьми свойств и сбрасывает стиль панели. Привязка самого механизма остаётся прежней. Нулевой run возвращает анимацию к исходной фазе. Положение задвижки определяется её отдельным значением.

### Общий PDL и окна

```json
[
  {"op":"faceplate","picture":"Drive20.pdl","name":"DriveA","prefix":"McpStat","x":16,"y":16,"width":316,"height":306},
  {"op":"faceplate","name":"DriveA","update":true,"x":24}
]
```

Это HMIPictureWindow. Откройте сам Drive20.pdl через graphics_read и меняйте объекты, скрипты, события и связи обычными операциями graphics_edit. Для нового варианта используйте source. При следующем запуске все окна загрузят сохранённый шаблон. В примере суффикс e вместе с префиксом McpStat даёт McpState. Не создавайте циклических ссылок между экранами. Для проверки вложенных объектов используйте wincc_runtime_observe с screen=Bench20 и objects=["Drive/Motor_Run","Drive/Motor_Rotor"]. Экспорт Designer показывает окна как прямоугольники с именем PDL.

### Нативный экземпляр WinCC

```json
[
  {"op":"nativeFaceplate","name":"MotorA","typeFile":"Existing.fpt","values":{"Left":40,"Top":30}},
  {"op":"nativeFaceplate","name":"MotorA","update":true,"values":{"UserData":"M1"},"bindings":{"Visible":"ShowMotor"}}
]
```

Экспериментальная операция для HMIFaceplateObject. Нужен существующий локальный тип. Для update тип можно опустить. Свойства и доступные метаданные published, dynamicable запрашиваются через graphics_read с name. Для замены динамики укажите unbind массивом имён перед bindings. Для существующего файла см. экспериментальную поддержку ниже. С настоящим FPT привязка не проверена. Создание пустых экземпляров заблокировано из-за зависания Designer при повторном открытии.


## Командная панель 0.20.0

Операция wincc_graphics_edit на экране PDL. Размер 350 × 90. Для каждого привода выделите собственный requestTag.

```json
[{"op":"commandPanel","name":"Unit","stateTag":"McpState","permitTag":"McpPermit21","requestTag":"McpRequest21","x":384,"y":143}]
```

ODK проверяет три различных внутренних WORD при генерации. Младшие биты stateTag имеют фиксированные маски 1 работа, 2 авария, 4 блокировка, 8 дистанционное управление. Для permitTag и requestTag используются следующие коды.

| Команда | Бит разрешения и код запроса | Дополнительные условия |
|---|---:|---|
| Пуск | 1 | Остановлен, нет аварии и блокировки |
| Стоп | 2 | Работает, в том числе при блокировке и аварии |
| Сброс | 4 | Остановлен, есть авария, нет блокировки |

Требуются дистанционный режим, хорошее качество всех трёх тегов и свободный запрос (0). Условия проверяются при показе кнопки и повторно в OnClick. Серый текст под кнопкой не обрабатывает команды. Причина выводится в Unit_Reason. Получатель должен обработать запрос и вернуть 0. Обратная связь и права не изменяются. Проверка и запись раздельны, межклиентской арбитрации нет. Панель стендовая. Маска разрешений не удостоверяет личность оператора. Интеграция с User Administrator и управление физическими выходами не реализованы.

## Типы Faceplate

wincc_faceplate_types перечисляет файлы .fpt и резервные .saf, включая подкаталоги GraCS. Для существующего .fpt в корне GraCS добавлен экспериментальный путь через graphics_read, graphics_edit, graphics_check, graphics_export и graphics_restore. Файл и проверочная копия сохраняют расширение. Применяются контроль хеша, запись через временный файл и проверка повторного открытия. При отказе Designer COM оригинал остаётся прежним. Запрещено создание типа из PDL. Недоступны создание нового типа, публикация интерфейса и конфигурирование локальных тегов. Без настоящего типа этот путь не подтверждён. Не применяйте к рабочим проектам.
