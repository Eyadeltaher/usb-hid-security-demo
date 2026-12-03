# شرح الملف: `app/server.py`

## وظيفة الملف
يعمل كخادم HTTP محلي خفيف مبني على المكتبة القياسية في Python (`http.server.ThreadingHTTPServer`) لتقديم ملفات واجهة الويب الساكنة وتوفير نقاط نهاية JSON للقراءة فقط من ملف نتائج محرك الكشف أو من البيانات التجريبية.

## أهم المكوّنات والدوال
- `DashboardHTTPServer`: فئة فرعية من `ThreadingHTTPServer` تحفظ مسار ملف JSONL (`data_file`) ومسار مجلد الواجهة (`static_dir`) ووقت بدء التشغيل (`started_at_utc`).
- `DashboardRequestHandler`: معالج طلبات `GET`؛ يدعم:
  - `/api/events`: يستدعي `read_detection_results()` ويعيد JSON مع `Cache-Control: no-store`.
  - `/api/demo`: يستدعي `get_demo_payload()` ويعيد البيانات التجريبية.
  - `/api/health`: يعيد حالة الخادم ومسار الملف ووجوده.
  - `/` والملفات الساكنة داخل `app/static/`: يطبق فحص `is_relative_to()` لمنع تجاوز المسار (Path Traversal).
- `create_server(host, port, data_file)`: دالة مصنعية لإنشاء الخادم (مفيدة للتشغيل والاختبار).
- `main(argv)`: نقطة الدخول عبر سطر الأوامر مع خيارات `--host` و`--port` و`--data-file` و`--open`، وقراءة `USB_HID_RESULTS_PATH`.

## البيانات التي يستقبلها أو ينتجها
- **المدخلات**: طلبات HTTP `GET` ومعاملات CLI أو المتغير البيئي `USB_HID_RESULTS_PATH`.
- **المخرجات**: ملفات HTML/CSS/JS الساكنة أو استجابات JSON بترميز UTF-8.

## علاقته بباقي ملفات التطبيق
- يربط بين طبقة البيانات (`data_reader.py` و`demo_data.py`) وطبقة العرض (`static/index.html` وما تستورده من ملفات).
- يُختبر عبر `ServerTests` في `app/tests/test_app.py`.

## طريقة التشغيل أو التحقق منه
من جذر المشروع:

```bash
python app/server.py --port 8080
```

ولتشغيل اختبارات الخادم:

```bash
python -m unittest app.tests.test_app.ServerTests -v
```
