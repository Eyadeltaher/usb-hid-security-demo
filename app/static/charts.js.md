# شرح الملف: `app/static/charts.js`

## وظيفة الملف
يرسم ثلاثة مخططات خفيفة باللغة الإنجليزية دون مكتبات خارجية استنادًا إلى الأحداث المصفّاة المتاحة فعليًا: `Keystroke Rate Timeline`، و`Severity Distribution`، و`Event Timeline`، مع التكيّف التلقائي مع الثيم الفاتح والداكن.

## أهم المكوّنات والدوال
- `SEVERITY_META`: تعريف المستويات الأربعة (`high`، `medium`، `low`، `info`) وتسمياتها الإنجليزية وألوانها الدلالية.
- `renderKeystrokeRateChart(container, scopeLabelEl, records)`: يحوّل قيم `behavior_summary.estimated_wpm` الفعلية إلى معدل تقريبي بالثانية (`KPS = WPM / 12`)، ويرسم منحنى SVG مع مساحة مظللة، وخط مرجعي متقطع عند `60 WPM = 5.0 KPS`، ونطاق تظليل أحمر خفيف للجلسات التي تبلغ عتبة 60 WPM أو تحمل خطورة متوسطة/عالية.
- `renderSeverityChart(container, records)`: يحسب عدد ونسبة كل مستوى خطورة في `records` ويعرض أشرطة نسبية أو رسالة عدم وجود بيانات.
- `chooseBucketConfig(spanMs)` و`formatBucketLabel(ms, sizeMs)`: يختاران دقة التجميع الزمني تلقائيًا (`1-minute`، `5-minute`، `Hourly`، أو `Daily` بتوقيت UTC) وفق المدى الزمني الفعلي.
- `renderTimelineChart(container, scopeLabelEl, records)`: يبني رسمًا بيانيًا مكدسًا بصيغة SVG ويعتمد على متغيري CSS `var(--chart-grid)` و`var(--chart-tick)` ليتناسب مع الثيم النشط.

## البيانات التي يستقبلها أو ينتجها
- **المدخلات**: حاويات DOM ومصفوفة السجلات المصفّاة (`[{ line_number, event }, ...]`).
- **المخرجات**: عناصر HTML/SVG داخل حاويات الرسوم البيانية.

## علاقته بباقي ملفات التطبيق
- يستورده `app/static/app.js` ويستدعيه عند تحديث البيانات أو تغيير الفلاتر.
- يعتمد على متغيرات الألوان في `app/static/styles.css`.

## طريقة التشغيل أو التحقق منه
شغّل الخادم وافتح الواجهة وتحقّق من تحديث الرسوم مع الفلاتر وتبديل الثيم.
