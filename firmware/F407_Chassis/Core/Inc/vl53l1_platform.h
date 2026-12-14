#ifndef _VL53L1_PLATFORM_H_
#define _VL53L1_PLATFORM_H_

#include "vl53l1_def.h"
#include "vl53l1_platform_log.h"

#include <string.h>

#ifdef __cplusplus
extern "C" {
#endif

#define VL53L1_DEFAULT_I2C_ADDR_8BIT (0x52U)

typedef struct {
	uint8_t I2cDevAddr;
	uint8_t comms_type;
	uint16_t comms_speed_khz;
	VL53L1_DevData_t Data;
} VL53L1_Dev_t;

typedef VL53L1_Dev_t *VL53L1_DEV;

#define VL53L1DevDataGet(Dev, field) ((Dev)->Data.field)
#define VL53L1DevDataSet(Dev, field, data) ((Dev)->Data.field = (data))
#define PALDevDataGet(Dev, field) VL53L1DevDataGet(Dev, field)
#define PALDevDataSet(Dev, field, data) VL53L1DevDataSet(Dev, field, data)

VL53L1_Error VL53L1_WriteMulti(VL53L1_DEV Dev, uint16_t index,
	uint8_t *pdata, uint32_t count);
VL53L1_Error VL53L1_ReadMulti(VL53L1_DEV Dev, uint16_t index,
	uint8_t *pdata, uint32_t count);
VL53L1_Error VL53L1_WrByte(VL53L1_DEV Dev, uint16_t index, uint8_t data);
VL53L1_Error VL53L1_WrWord(VL53L1_DEV Dev, uint16_t index, uint16_t data);
VL53L1_Error VL53L1_WrDWord(VL53L1_DEV Dev, uint16_t index, uint32_t data);
VL53L1_Error VL53L1_UpdateByte(VL53L1_DEV Dev, uint16_t index,
	uint8_t AndData, uint8_t OrData);
VL53L1_Error VL53L1_RdByte(VL53L1_DEV Dev, uint16_t index, uint8_t *data);
VL53L1_Error VL53L1_RdWord(VL53L1_DEV Dev, uint16_t index, uint16_t *data);
VL53L1_Error VL53L1_RdDWord(VL53L1_DEV Dev, uint16_t index,
	uint32_t *data);
VL53L1_Error VL53L1_WaitUs(VL53L1_DEV Dev, int32_t wait_us);
VL53L1_Error VL53L1_WaitMs(VL53L1_DEV Dev, int32_t wait_ms);
VL53L1_Error VL53L1_GetTickCount(uint32_t *ptick_count_ms);
VL53L1_Error VL53L1_WaitValueMaskEx(VL53L1_DEV Dev, uint32_t timeout_ms,
	uint16_t index, uint8_t value, uint8_t mask, uint32_t poll_delay_ms);

#ifdef __cplusplus
}
#endif

#endif /* _VL53L1_PLATFORM_H_ */
