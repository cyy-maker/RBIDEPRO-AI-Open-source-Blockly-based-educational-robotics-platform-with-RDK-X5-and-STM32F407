#ifndef APP_TOF_H
#define APP_TOF_H

#include <stdbool.h>
#include <stdint.h>

bool APP_TOF_Init(void);
void APP_TOF_Task(void);

uint16_t APP_TOF_GetLeftMM(void);
uint16_t APP_TOF_GetRightMM(void);
uint16_t APP_TOF_GetRearMM(void);

bool APP_TOF_LeftValid(void);
bool APP_TOF_RightValid(void);
bool APP_TOF_RearValid(void);

uint8_t APP_TOF_GetI2CPresenceMask(void);
uint8_t APP_TOF_GetLeftInitStatus(void);
uint8_t APP_TOF_GetRightInitStatus(void);
uint8_t APP_TOF_GetRearInitStatus(void);
uint8_t APP_TOF_GetLeftFailStage(void);
uint8_t APP_TOF_GetRightFailStage(void);
uint8_t APP_TOF_GetRearFailStage(void);

#endif /* APP_TOF_H */
