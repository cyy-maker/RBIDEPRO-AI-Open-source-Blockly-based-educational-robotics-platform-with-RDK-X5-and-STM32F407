#include "vl53l0x_platform.h"

#include "main.h"

extern I2C_HandleTypeDef hi2c2;

#define VL53L0X_I2C_TIMEOUT_MS 5U

static VL53L0X_Error VL53L0X_HalStatusToError(HAL_StatusTypeDef status)
{
	return (status == HAL_OK) ? VL53L0X_ERROR_NONE :
		VL53L0X_ERROR_CONTROL_INTERFACE;
}

static VL53L0X_Error VL53L0X_CheckParams(VL53L0X_DEV Dev, const uint8_t *data,
	uint32_t count)
{
	if ((Dev == NULL) || ((data == NULL) && (count > 0U)) ||
		(count > UINT16_MAX)) {
		return VL53L0X_ERROR_INVALID_PARAMS;
	}

	return VL53L0X_ERROR_NONE;
}

VL53L0X_Error VL53L0X_WriteMulti(VL53L0X_DEV Dev, uint8_t index,
	uint8_t *pdata, uint32_t count)
{
	VL53L0X_Error status = VL53L0X_CheckParams(Dev, pdata, count);

	if (status != VL53L0X_ERROR_NONE) {
		return status;
	}

	return VL53L0X_HalStatusToError(HAL_I2C_Mem_Write(&hi2c2,
		Dev->I2cDevAddr, (uint16_t)index, I2C_MEMADD_SIZE_8BIT, pdata,
		(uint16_t)count, VL53L0X_I2C_TIMEOUT_MS));
}

VL53L0X_Error VL53L0X_ReadMulti(VL53L0X_DEV Dev, uint8_t index,
	uint8_t *pdata, uint32_t count)
{
	VL53L0X_Error status = VL53L0X_CheckParams(Dev, pdata, count);

	if (status != VL53L0X_ERROR_NONE) {
		return status;
	}

	return VL53L0X_HalStatusToError(HAL_I2C_Mem_Read(&hi2c2,
		Dev->I2cDevAddr, (uint16_t)index, I2C_MEMADD_SIZE_8BIT, pdata,
		(uint16_t)count, VL53L0X_I2C_TIMEOUT_MS));
}

VL53L0X_Error VL53L0X_WrByte(VL53L0X_DEV Dev, uint8_t index, uint8_t data)
{
	return VL53L0X_WriteMulti(Dev, index, &data, 1U);
}

VL53L0X_Error VL53L0X_WrWord(VL53L0X_DEV Dev, uint8_t index, uint16_t data)
{
	uint8_t buffer[2];

	buffer[0] = (uint8_t)((data >> 8) & 0xFFU);
	buffer[1] = (uint8_t)(data & 0xFFU);

	return VL53L0X_WriteMulti(Dev, index, buffer, 2U);
}

VL53L0X_Error VL53L0X_WrDWord(VL53L0X_DEV Dev, uint8_t index, uint32_t data)
{
	uint8_t buffer[4];

	buffer[0] = (uint8_t)((data >> 24) & 0xFFU);
	buffer[1] = (uint8_t)((data >> 16) & 0xFFU);
	buffer[2] = (uint8_t)((data >> 8) & 0xFFU);
	buffer[3] = (uint8_t)(data & 0xFFU);

	return VL53L0X_WriteMulti(Dev, index, buffer, 4U);
}

VL53L0X_Error VL53L0X_UpdateByte(VL53L0X_DEV Dev, uint8_t index,
	uint8_t AndData, uint8_t OrData)
{
	uint8_t data;
	VL53L0X_Error status = VL53L0X_RdByte(Dev, index, &data);

	if (status != VL53L0X_ERROR_NONE) {
		return status;
	}

	data = (data & AndData) | OrData;

	return VL53L0X_WrByte(Dev, index, data);
}

VL53L0X_Error VL53L0X_RdByte(VL53L0X_DEV Dev, uint8_t index, uint8_t *data)
{
	return VL53L0X_ReadMulti(Dev, index, data, 1U);
}

VL53L0X_Error VL53L0X_RdWord(VL53L0X_DEV Dev, uint8_t index, uint16_t *data)
{
	uint8_t buffer[2];
	VL53L0X_Error status;

	if (data == NULL) {
		return VL53L0X_ERROR_INVALID_PARAMS;
	}

	status = VL53L0X_ReadMulti(Dev, index, buffer, 2U);
	if (status == VL53L0X_ERROR_NONE) {
		*data = ((uint16_t)buffer[0] << 8) | (uint16_t)buffer[1];
	}

	return status;
}

VL53L0X_Error VL53L0X_RdDWord(VL53L0X_DEV Dev, uint8_t index, uint32_t *data)
{
	uint8_t buffer[4];
	VL53L0X_Error status;

	if (data == NULL) {
		return VL53L0X_ERROR_INVALID_PARAMS;
	}

	status = VL53L0X_ReadMulti(Dev, index, buffer, 4U);
	if (status == VL53L0X_ERROR_NONE) {
		*data = ((uint32_t)buffer[0] << 24) |
			((uint32_t)buffer[1] << 16) |
			((uint32_t)buffer[2] << 8) |
			(uint32_t)buffer[3];
	}

	return status;
}

VL53L0X_Error VL53L0X_PollingDelay(VL53L0X_DEV Dev)
{
	(void)Dev;
	HAL_Delay(1U);
	return VL53L0X_ERROR_NONE;
}
