# شرح الملف: `app/demo_data.py`

## وظيفة الملف
يوفر مجموعة أحداث تجريبية مصممة توضيحيًا (Synthetic Demo Data) مطابقة تمامًا لمخطط `detection/engine/OUTPUT_SCHEMA.md` وقواعد `detection/engine/rules.py`، وذلك لاستخدامها في معاينة الداشبورد عندما لا يتوفر ملف نتائج حي بعد، مع تعليمها بوضوح على أنها بيانات تجريبية.

## أهم المكوّنات والدوال
- `DEMO_EVENTS`: قائمة ثابتة من 10 سجلات تغطي `device_connected`، `device_disconnected`، و`behavior_report` بمستويات خطورة `info`، `low`، `medium`، و`high`، وتستخدم معرّفات المؤشرات الفعلية مثل `new_hid_device`، `composite_device`، `typing_started_immediately`، `high_typing_speed`، `regular_key_timing`، `network_tool_near_plug`، `interpreter_near_plug`، و`permission_tool_near_plug`.
- `get_demo_payload()`: يغلّف `DEMO_EVENTS` بنفس هيكل استجابة `read_detection_results()` مع ضبط `is_demo=True` و`source.mode="demo"` وحساب الملخص عبر `summarize_records()` من `data_reader.py`.

## البيانات التي يستقبلها أو ينتجها
- **المدخلات**: لا يستقبل مدخلات خارجية.
- **المخرجات**: قاموس استجابة متكامل يحمل علامة `is_demo: True` ومسارًا رمزيًا `synthetic://demo_data.py` حتى لا تُعرض الأحداث كأنها حقيقية.

## علاقته بباقي ملفات التطبيق
- يستورد `summarize_records` من `app/data_reader.py`.
- يستدعيه `app/server.py` لتقديم نقطة النهاية `/api/demo`.
- تتحقق اختبارات `DemoDataTests` في `app/tests/test_app.py` من التزامه بالمخطط وتعليمه كبيانات تجريبية.

## طريقة التشغيل أو التحقق منه
```bash
python -m unittest app.tests.test_app.DemoDataTests -v
```
