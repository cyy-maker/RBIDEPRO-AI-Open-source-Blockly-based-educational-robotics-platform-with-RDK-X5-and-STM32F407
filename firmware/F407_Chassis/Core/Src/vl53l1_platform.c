#include "vl53l1_platform.h"

#include "main.h"

extern I2C_HandleTypeDef hi2c2;

#define VL53L1_I2C_TIMEOUT_MS 100U

static VL53L1_Error VL53L1_HalStatusToError(HAL_StatusTypeDef status)
{
	return (status == HAL_OK) ? VL53L1_ERROR_NONE :
		VL53L1_ERROR_CONTROL_INTERFACE;
}

static VL53L1_Error VL53L1_CheckParams(VL53L1_DEV Dev, const uint8_t *data,
	uint32_t count)
{
	if ((Dev == NULL) || ((data == NULL) && (count > 0U)) ||
		(count > UINT16_MAX)) {
		return VL53L1_ERROR_INVALID_PARAMS;
	}

	return VL53L1_ERROR_NONE;
}

VL53L1_Error VL53L1_WriteMulti(VL53L1_DEV Dev, uint16_t index,
	uint8_t *pdata, uint32_t count)
{
	VL53L1_Error status = VL53L1_CheckParams(Dev, pdata, count);

	if (status != VL53L1_ERROR_NONE) {
		return status;
	}

	return VL53L1_HalStatusToError(HAL_I2C_Mem_Write(&hi2c2,
		Dev->I2cDevAddr, index, I2C_MEMADD_SIZE_16BIT, pdata,
		(uint16_t)count, VL53L1_I2C_TIMEOUT_MS));
}

VL53L1_Error VL53L1_ReadMulti(VL53L1_DEV Dev, uint16_t index,
	uint8_t *pdata, uint32_t count)
{
	VL53L1_Error status = VL53L1_CheckParams(Dev, pdata, count);

	if (status != VL53L1_ERROR_NONE) {
		return status;
	}

	return VL53L1_HalStatusToError(HAL_I2C_Mem_Read(&hi2c2,
		Dev->I2cDevAddr, index, I2C_MEMADD_SIZE_16BIT, pdata,
		(uint16_t)count, VL53L1_I2C_TIMEOUT_MS));
}

VL53L1_Error VL53L1_WrByte(VL53L1_DEV Dev, uint16_t index, uint8_t data)
{
	return VL53L1_WriteMulti(Dev, index, &data, 1U);
}

VL53L1_Error VL53L1_WrWord(VL53L1_DEV Dev, uint16_t index, uint16_t data)
{
	uint8_t buffer[2];

	buffer[0] = (uint8_t)((data >> 8) & 0xFFU);
	buffer[1] = (uint8_t)(data & 0xFFU);

	return VL53L1_WriteMulti(Dev, index, buffer, 2U);
}

VL53L1_Error VL53L1_WrDWord(VL53L1_DEV Dev, uint16_t index, uint32_t data)
{
	uint8_t buffer[4];

	buffer[0] = (uint8_t)((data >> 24) & 0xFFU);
	buffer[1] = (uint8_t)((data >> 16) & 0xFFU);
	buffer[2] = (uint8_t)((data >> 8) & 0xFFU);
	buffer[3] = (uint8_t)(data & 0xFFU);

	return VL53L1_WriteMulti(Dev, index, buffer, 4U);
}

VL53L1_Error VL53L1_UpdateByte(VL53L1_DEV Dev, uint16_t index,
	uint8_t AndData, uint8_t OrData)
{
	uint8_t data;
	VL53L1_Error status = VL53L1_RdByte(Dev, index, &data);

	if (status != VL53L1_ERROR_NONE) {
		return status;
	}

	data = (data & AndData) | OrData;

	return VL53L1_WrByte(Dev, index, data);
}

VL53L1_Error VL53L1_RdByte(VL53L1_DEV Dev, uint16_t index, uint8_t *data)
{
	return VL53L1_ReadMulti(Dev, index, data, 1U);
}

VL53L1_Error VL53L1_RdWord(VL53L1_DEV Dev, uint16_t index, uint16_t *data)
{
	uint8_t buffer[2];
	VL53L1_Error status;

	if (data == NULL) {
		return VL53L1_ERROR_INVALID_PARAMS;
	}

	status = VL53L1_ReadMulti(Dev, index, buffer, 2U);
	if (status == VL53L1_ERROR_NONE) {
		*data = ((uint16_t)buffer[0] << 8) | (uint16_t)buffer[1];
	}

	return status;
}

VL53L1_Error VL53L1_RdDWord(VL53L1_DEV Dev, uint16_t index, uint32_t *data)
{
	uint8_t buffer[4];
	VL53L1_Error status;

	if (data == NULL) {
		return VL53L1_ERROR_INVALID_PARAMS;
	}

	status = VL53L1_ReadMulti(Dev, index, buffer, 4U);
	if (status == VL53L1_ERROR_NONE) {
		*data = ((uint32_t)buffer[0] << 24) |
			((uint32_t)buffer[1] << 16) |
			((uint32_t)buffer[2] << 8) |
			(uint32_t)buffer[3];
	}

	return status;
}

VL53L1_Error VL53L1_WaitUs(VL53L1_DEV Dev, int32_t wait_us)
{
	(void)Dev;

	if (wait_us > 0) {
		HAL_Delay((uint32_t)((wait_us + 999) / 1000));
	}

	return VL53L1_ERROR_NONE;
}

VL53L1_Error VL53L1_WaitMs(VL53L1_DEV Dev, int32_t wait_ms)
{
	(void)Dev;

	if (wait_ms > 0) {
		HAL_Delay((uint32_t)wait_ms);
	}

	return VL53L1_ERROR_NONE;
}

VL53L1_Error VL53L1_GetTickCount(uint32_t *ptick_count_ms)
{
	if (ptick_count_ms == NULL) {
		return VL53L1_ERROR_INVALID_PARAMS;
	}

	*ptick_count_ms = HAL_GetTick();
	return VL53L1_ERROR_NONE;
}

VL53L1_Error VL53L1_WaitValueMaskEx(VL53L1_DEV Dev, uint32_t timeout_ms,
	uint16_t index, uint8_t value, uint8_t mask, uint32_t poll_delay_ms)
{
	uint32_t start_tick = HAL_GetTick();
	uint8_t data = 0U;
	VL53L1_Error status = VL53L1_ERROR_NONE;

	do {
		status = VL53L1_RdByte(Dev, index, &data);
		if (status != VL53L1_ERROR_NONE) {
			return status;
		}

		if ((data & mask) == value) {
			return VL53L1_ERROR_NONE;
		}

		if (poll_delay_ms > 0U) {
			HAL_Delay(poll_delay_ms);
		}
	} while ((uint32_t)(HAL_GetTick() - start_tick) < timeout_ms);

	return VL53L1_ERROR_TIME_OUT;
}
