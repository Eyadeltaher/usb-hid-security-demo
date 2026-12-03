# شرح الملف: `app/static/app.js`

## وظيفة الملف
يدير منطق واجهة الداشبورد بالكامل باللغة الإنجليزية: التنقل بين أقسام الشريط الجانبي، حفظ وتبديل الثيم (`light` / `dark`)، الجلب الدوري من الخادم المحلي، التبديل بين المصدر الحي والبيانات التجريبية، الفلاتر والبحث، بناء جدول أجهزة USB وعرض تفاصيل الأحداث والحالات.

## أهم المكوّنات والدوال
- `state`: يحفظ `mode` (`live`/`demo`)، `activeView` (`overview`/`devices`/`events`/`monitor`)، `theme` (`light`/`dark`)، `pollingEnabled`، `payload`، `selectedKey`، و`filters`.
- `applyTheme(theme)`: يطبّق `data-theme` على `document.documentElement` ويحفظ الاختيار في `localStorage`.
- `renderNavigation()`: يتحكم في إبراز القسم النشط بالشريط الجانبي، إظهار/إخفاء الأقسام، وتحديث شارات عدد الأجهزة المتصلة والتنبيهات.
- `buildDeviceHistory()` و`renderDevicesView()`: يشتقان سجل أجهزة USB المتصلة والمفصولة من أحداث المحرك فقط، مع إمكانية النقر على صف جهاز لتصفية أحداثه في `Detection Events`.
- `renderMonitorView()`: يعرض حالة ملف JSONL وخصائصه ولقطة JSON موجزة داخل لوحة كود داكنة.
- `renderAll()`: يستدعي `renderKeystrokeRateChart` و`renderSeverityChart` و`renderTimelineChart` على السجلات المصفّاة، ويضبط إظهار شارة `Demo Data` داخل بطاقة `Keystroke Rate Timeline`.
- `fetchData()`، `getFilteredRecords()`، `renderBanners()`، `renderEventsTable()`، `renderDetailPanel()`: تعالج الجلب، التصفية، حالات غياب الملف والأخطاء (`missing`، `empty`، `read_error`، `invalid_data`، `partial_error`، `is_demo`)، وعرض التفاصيل بأمان عبر `escapeHtml()`.

## البيانات التي يستقبلها أو ينتجها
- **المدخلات**: استجابات JSON من `/api/events` و`/api/demo` وتفاعلات المستخدم.
- **المخرجات**: تحديث جميع الأقسام والرسوم البيانية وحفظ تفضيل الثيم محليًا.

## علاقته بباقي ملفات التطبيق
- يُحمّل من `app/static/index.html` ويستورد دوال الرسم من `app/static/charts.js`، ويتصل بنقاط النهاية في `app/server.py`.

## طريقة التشغيل أو التحقق منه
شغّل `python app/server.py` وافتح `http://127.0.0.1:8080/` للتحقق من جميع الأقسام، الفلاتر، الوضع التجريبي، وتبديل الثيم.
