#ifndef APP_CAN_H
#define APP_CAN_H

#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

extern volatile uint32_t can_rx_count;
extern volatile uint32_t can_ping_count;
extern volatile uint32_t can_tx_count;
extern volatile uint32_t can_error_count;
extern volatile uint32_t can_last_error;

void AppCAN_Init(void);
void AppCAN_Task(void);
void AppCAN_SendMotorDriverStatus(uint16_t battery_raw_low16);

#ifdef __cplusplus
}
#endif

#endif /* APP_CAN_H */
