# USB HID Security Demo — Monitoring Dashboard (`app/`)

لوحة مراقبة دفاعية محلية لعرض نتائج محرك الكشف (`detection/engine`) لحظيًا وبأسلوب واضح ومنظم.

## التكامل والافتراضات التشغيلية

- يكتب محرك الكشف النتائج بصيغة **JSONL** إلى المسار:
  `detection/engine/output/detection_results.jsonl`
- لا يوفر محرك الكشف حاليًا أي HTTP API أو WebSocket؛ لذلك يعمل `app/server.py` كخادم محلي خفيف يقرأ ملف JSONL دوريًا عبر `app/data_reader.py` ويعرضه للواجهة عبر نقاط نهاية HTTP للقراءة فقط (`/api/events` و`/api/demo` و`/api/health`).
- الداشبورد لا تعدّل ملف نتائج المحرك، ولا تجمع محتوى ضغطات المفاتيح، ولا تنفّذ أي إجراءات هجومية أو منع تلقائي.

## المتطلبات والتشغيل

يعتمد التطبيق بالكامل على **المكتبة القياسية في Python 3** دون أي حزم خارجية (لا يحتاج `pip install` أو `npm install`).

من جذر المشروع (`D:\3rd_Hasibat\project_org`):

```bash
python app/server.py
```

ثم افتح المتصفح على:

```text
http://127.0.0.1:8080/
```

خيارات إضافية:

- تحديد منفذ مخصص: `python app/server.py --port 9000`
- تحديد مسار ملف JSONL مختلف: `python app/server.py --data-file /path/to/detection_results.jsonl` (أو عبر المتغير البيئي `USB_HID_RESULTS_PATH`)
- فتح المتصفح تلقائيًا عند التشغيل: `python app/server.py --open`

## التحقق والاختبارات

لتشغيل الاختبارات الآلية لمكونات الداشبورد من جذر المشروع:

```bash
python -m unittest discover -s app/tests -v
```

## بنية الملفات داخل `app/`

- `data_reader.py` (+ `data_reader.py.md`): قراءة وتحليل ملف `detection_results.jsonl` سطرًا بسطر وحساب الملخصات.
- `demo_data.py` (+ `demo_data.py.md`): بيانات تجريبية معلّمة بوضوح ومطابقة لمخطط `OUTPUT_SCHEMA.md`.
- `server.py` (+ `server.py.md`): خادم HTTP محلي لتقديم الواجهة ونقاط نهاية القراءة.
- `static/index.html` (+ `static/index.html.md`): هيكل واجهة المراقبة.
- `static/styles.css` (+ `static/styles.css.md`): تنسيقات الواجهة المتجاوبة والألوان الدلالية الهادئة.
- `static/charts.js` (+ `static/charts.js.md`): الرسوم البيانية لتوزيع الخطورة والتوزيع الزمني.
- `static/app.js` (+ `static/app.js.md`): منطق الواجهة، الفلاتر، البحث، التحديث الدوري، وعرض التفاصيل والحالات.
- `tests/test_app.py` (+ `tests/test_app.py.md`): اختبارات الوحدة والتكامل للقارئ والبيانات التجريبية والخادم.
