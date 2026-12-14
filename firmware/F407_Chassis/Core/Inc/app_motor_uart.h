#ifndef APP_MOTOR_UART_H
#define APP_MOTOR_UART_H

#include <stdbool.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

extern volatile uint32_t motor_uart_rx_frames;
extern volatile uint32_t motor_uart_tx_frames;
extern volatile uint32_t motor_uart_parse_errors;
extern volatile int32_t motor_battery_raw;
extern int32_t motor_encoder_total[4];
extern int16_t motor_encoder_step[4];
extern int16_t motor_speed[4];
extern volatile uint32_t motor_last_rx_tick;
extern volatile uint8_t motor_query_battery_request;

void AppMotorUART_Init(void);
void AppMotorUART_Task(void);

bool MotorUART_SetPWM(int16_t m1, int16_t m2, int16_t m3, int16_t m4);
bool MotorUART_SetSpeed(int16_t m1, int16_t m2, int16_t m3, int16_t m4);
bool MotorUART_Stop(void);
bool MotorUART_QueryBattery(void);
bool MotorUART_QueryEncoder20ms(void);
bool MotorUART_QueryEncoderTotal(void);

void MotorUART_RequestBatteryQuery(void);
void MotorUART_RequestPWM(int16_t m1, int16_t m2, int16_t m3, int16_t m4);
void MotorUART_RequestSpeed(int16_t m1, int16_t m2, int16_t m3, int16_t m4);
void MotorUART_RequestStop(void);

#ifdef __cplusplus
}
#endif

#endif /* APP_MOTOR_UART_H */
