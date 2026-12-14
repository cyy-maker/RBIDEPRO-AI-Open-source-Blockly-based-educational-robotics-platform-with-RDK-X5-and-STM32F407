#include "app_tof.h"

#include "main.h"
#include "vl53l1_api.h"
#include "vl53l1_register_map.h"

#define TOF_ADDR_DEFAULT_8BIT 0x52U
#define TOF_ADDR_LEFT_8BIT 0x60U
#define TOF_ADDR_RIGHT_8BIT 0x62U
#define TOF_ADDR_REAR_8BIT 0x64U

#define TOF_I2C_PROBE_TIMEOUT_MS 2U
#define TOF_ID_MODEL_EXPECTED 0xEAU
#define TOF_ID_MODULE_EXPECTED 0xCCU
#define TOF_TIMING_BUDGET_US 50000U
#define TOF_INTER_MEASUREMENT_MS 60U

#define TOF_INIT_STAGE_NONE 0U
#define TOF_INIT_STAGE_BOOT 1U
#define TOF_INIT_STAGE_MODEL_ID 2U
#define TOF_INIT_STAGE_SET_ADDRESS 3U
#define TOF_INIT_STAGE_NEW_ADDRESS 4U
#define TOF_INIT_STAGE_DATA_INIT 5U
#define TOF_INIT_STAGE_STATIC_INIT 6U
#define TOF_INIT_STAGE_SET_DISTANCE_MODE 0x71U
#define TOF_INIT_STAGE_TIMING_BUDGET 0x72U
#define TOF_INIT_STAGE_INTER_MEASUREMENT 0x73U
#define TOF_INIT_STAGE_START_MEASUREMENT 0x74U

typedef enum {
	TOF_SENSOR_LEFT = 0,
	TOF_SENSOR_RIGHT,
	TOF_SENSOR_REAR,
	TOF_SENSOR_COUNT
} APP_TOF_SensorId;

typedef struct {
	VL53L1_Dev_t dev;
	uint16_t mm;
	bool valid;
	bool ready;
} APP_TOF_Sensor;

static APP_TOF_Sensor tof_sensors[TOF_SENSOR_COUNT];
static bool tof_any_ready = false;
static uint8_t tof_i2c_presence_mask = 0U;
static uint8_t tof_init_status[TOF_SENSOR_COUNT] = {0U};
static uint8_t tof_fail_stage[TOF_SENSOR_COUNT] = {0U};

extern I2C_HandleTypeDef hi2c2;

static void APP_TOF_WriteXshut(GPIO_TypeDef *port, uint16_t pin,
	GPIO_PinState state)
{
	HAL_GPIO_WritePin(port, pin, state);
}

static void APP_TOF_AllXshutLow(void)
{
	APP_TOF_WriteXshut(TOF_LEFT_XSHUT_GPIO_Port, TOF_LEFT_XSHUT_Pin,
		GPIO_PIN_RESET);
	APP_TOF_WriteXshut(TOF_RIGHT_XSHUT_GPIO_Port, TOF_RIGHT_XSHUT_Pin,
		GPIO_PIN_RESET);
	APP_TOF_WriteXshut(TOF_REAR_XSHUT_GPIO_Port, TOF_REAR_XSHUT_Pin,
		GPIO_PIN_RESET);
}

static bool APP_TOF_StatusOK(VL53L1_Error status)
{
	return status == VL53L1_ERROR_NONE;
}

static bool APP_TOF_IsAddressReady8(uint8_t addr_8bit)
{
	return HAL_I2C_IsDeviceReady(&hi2c2, (uint16_t)addr_8bit, 2U,
		TOF_I2C_PROBE_TIMEOUT_MS) == HAL_OK;
}

static uint8_t APP_TOF_ProbeI2CPresenceMask(void)
{
	uint8_t mask = 0U;

	if (APP_TOF_IsAddressReady8(TOF_ADDR_DEFAULT_8BIT)) {
		mask |= 0x01U;
	}
	if (APP_TOF_IsAddressReady8(TOF_ADDR_LEFT_8BIT)) {
		mask |= 0x02U;
	}
	if (APP_TOF_IsAddressReady8(TOF_ADDR_RIGHT_8BIT)) {
		mask |= 0x04U;
	}
	if (APP_TOF_IsAddressReady8(TOF_ADDR_REAR_8BIT)) {
		mask |= 0x08U;
	}

	return mask;
}

static void APP_TOF_SetDefaultDev(VL53L1_Dev_t *dev)
{
	*dev = (VL53L1_Dev_t){0};
	dev->I2cDevAddr = TOF_ADDR_DEFAULT_8BIT;
	dev->comms_type = VL53L1_I2C;
	dev->comms_speed_khz = 100U;
}

static void APP_TOF_RecordInitSuccess(APP_TOF_SensorId id)
{
	tof_init_status[id] = 0U;
	tof_fail_stage[id] = TOF_INIT_STAGE_NONE;
}

static void APP_TOF_RecordInitFailure(APP_TOF_SensorId id,
	VL53L1_Error status, uint8_t stage)
{
	tof_init_status[id] = (uint8_t)status;
	tof_fail_stage[id] = stage;
}

static bool APP_TOF_IsValidRangeStatus(uint8_t range_status)
{
	return (range_status == VL53L1_RANGESTATUS_RANGE_VALID) ||
		(range_status ==
			VL53L1_RANGESTATUS_RANGE_VALID_NO_WRAP_CHECK_FAIL) ||
		(range_status == VL53L1_RANGESTATUS_RANGE_VALID_MERGED_PULSE);
}

static bool APP_TOF_CheckIdentity(VL53L1_DEV dev, VL53L1_Error *status)
{
	uint8_t model_id = 0U;
	uint8_t module_type = 0U;

	*status = VL53L1_RdByte(dev, VL53L1_IDENTIFICATION__MODEL_ID,
		&model_id);
	if (*status != VL53L1_ERROR_NONE) {
		return false;
	}

	*status = VL53L1_RdByte(dev, VL53L1_IDENTIFICATION__MODULE_TYPE,
		&module_type);
	if (*status != VL53L1_ERROR_NONE) {
		return false;
	}

	if ((model_id != TOF_ID_MODEL_EXPECTED) ||
		(module_type != TOF_ID_MODULE_EXPECTED)) {
		*status = VL53L1_ERROR_CONTROL_INTERFACE;
		return false;
	}

	return true;
}

static VL53L1_Error APP_TOF_ConfigAndStart(VL53L1_DEV dev,
	uint8_t *fail_stage)
{
	VL53L1_Error status;

	status = VL53L1_SetDistanceMode(dev, VL53L1_DISTANCEMODE_LONG);
	if (status != VL53L1_ERROR_NONE) {
		*fail_stage = TOF_INIT_STAGE_SET_DISTANCE_MODE;
		return status;
	}

	status = VL53L1_SetMeasurementTimingBudgetMicroSeconds(dev,
		TOF_TIMING_BUDGET_US);
	if (status != VL53L1_ERROR_NONE) {
		*fail_stage = TOF_INIT_STAGE_TIMING_BUDGET;
		return status;
	}

	status = VL53L1_SetInterMeasurementPeriodMilliSeconds(dev,
		TOF_INTER_MEASUREMENT_MS);
	if (status != VL53L1_ERROR_NONE) {
		*fail_stage = TOF_INIT_STAGE_INTER_MEASUREMENT;
		return status;
	}

	status = VL53L1_StartMeasurement(dev);
	if (status != VL53L1_ERROR_NONE) {
		*fail_stage = TOF_INIT_STAGE_START_MEASUREMENT;
	}

	return status;
}

static bool APP_TOF_InitSensor(APP_TOF_SensorId id, GPIO_TypeDef *port,
	uint16_t pin, uint8_t new_addr_8bit)
{
	bool address_verified = false;
	VL53L1_Error status;
	uint8_t fail_stage = TOF_INIT_STAGE_BOOT;
	APP_TOF_Sensor *sensor = &tof_sensors[id];

	tof_init_status[id] = 0xFFU;
	tof_fail_stage[id] = TOF_INIT_STAGE_BOOT;
	APP_TOF_SetDefaultDev(&sensor->dev);
	sensor->mm = 0U;
	sensor->valid = false;
	sensor->ready = false;

	APP_TOF_WriteXshut(port, pin, GPIO_PIN_SET);
	HAL_Delay(20U);

	status = VL53L1_ERROR_CONTROL_INTERFACE;
	if (!APP_TOF_IsAddressReady8(TOF_ADDR_DEFAULT_8BIT)) {
		goto fail;
	}

	status = VL53L1_WaitDeviceBooted(&sensor->dev);
	if (!APP_TOF_StatusOK(status)) {
		goto fail;
	}

	fail_stage = TOF_INIT_STAGE_MODEL_ID;
	if (!APP_TOF_CheckIdentity(&sensor->dev, &status)) {
		goto fail;
	}

	fail_stage = TOF_INIT_STAGE_SET_ADDRESS;
	status = VL53L1_SetDeviceAddress(&sensor->dev, new_addr_8bit);
	if (!APP_TOF_StatusOK(status)) {
		goto fail;
	}

	sensor->dev.I2cDevAddr = new_addr_8bit;
	HAL_Delay(10U);

	fail_stage = TOF_INIT_STAGE_NEW_ADDRESS;
	status = VL53L1_ERROR_CONTROL_INTERFACE;
	if (!APP_TOF_IsAddressReady8(new_addr_8bit) ||
		APP_TOF_IsAddressReady8(TOF_ADDR_DEFAULT_8BIT)) {
		goto fail;
	}
	address_verified = true;

	fail_stage = TOF_INIT_STAGE_DATA_INIT;
	status = VL53L1_DataInit(&sensor->dev);
	if (!APP_TOF_StatusOK(status)) {
		goto fail;
	}

	fail_stage = TOF_INIT_STAGE_STATIC_INIT;
	status = VL53L1_StaticInit(&sensor->dev);
	if (!APP_TOF_StatusOK(status)) {
		goto fail;
	}

	fail_stage = TOF_INIT_STAGE_SET_DISTANCE_MODE;
	status = APP_TOF_ConfigAndStart(&sensor->dev, &fail_stage);
	if (!APP_TOF_StatusOK(status)) {
		goto fail;
	}

	sensor->ready = true;
	APP_TOF_RecordInitSuccess(id);
	return true;

fail:
	APP_TOF_RecordInitFailure(id, status, fail_stage);
	if (!address_verified) {
		APP_TOF_WriteXshut(port, pin, GPIO_PIN_RESET);
	}
	return false;
}

bool APP_TOF_Init(void)
{
	bool left_ok;
	bool right_ok;
	bool rear_ok;

	APP_TOF_AllXshutLow();
	HAL_Delay(20U);

	left_ok = APP_TOF_InitSensor(TOF_SENSOR_LEFT,
		TOF_LEFT_XSHUT_GPIO_Port, TOF_LEFT_XSHUT_Pin,
		TOF_ADDR_LEFT_8BIT);
	right_ok = APP_TOF_InitSensor(TOF_SENSOR_RIGHT,
		TOF_RIGHT_XSHUT_GPIO_Port, TOF_RIGHT_XSHUT_Pin,
		TOF_ADDR_RIGHT_8BIT);
	rear_ok = APP_TOF_InitSensor(TOF_SENSOR_REAR,
		TOF_REAR_XSHUT_GPIO_Port, TOF_REAR_XSHUT_Pin,
		TOF_ADDR_REAR_8BIT);

	tof_i2c_presence_mask = APP_TOF_ProbeI2CPresenceMask();
	tof_any_ready = left_ok || right_ok || rear_ok;

	return left_ok && right_ok && rear_ok;
}

static void APP_TOF_TaskSensor(APP_TOF_Sensor *sensor)
{
	uint8_t data_ready = 0U;
	VL53L1_RangingMeasurementData_t data = {0};
	VL53L1_Error status;

	if (!sensor->ready) {
		return;
	}

	status = VL53L1_GetMeasurementDataReady(&sensor->dev, &data_ready);
	if (!APP_TOF_StatusOK(status)) {
		sensor->valid = false;
		return;
	}

	if (data_ready == 0U) {
		return;
	}

	status = VL53L1_GetRangingMeasurementData(&sensor->dev, &data);
	if (APP_TOF_StatusOK(status) &&
		APP_TOF_IsValidRangeStatus(data.RangeStatus) &&
		(data.RangeMilliMeter >= 0)) {
		sensor->mm = (uint16_t)data.RangeMilliMeter;
		sensor->valid = true;
	} else {
		sensor->valid = false;
	}

	(void)VL53L1_ClearInterruptAndStartMeasurement(&sensor->dev);
}

/* 各测距通道独立更新，通信可用与瞬时有效距离应分别判断。
 * Update range channels independently; communication and current range validity are separate. */
void APP_TOF_Task(void)
{
	if (!tof_any_ready) {
		return;
	}

	APP_TOF_TaskSensor(&tof_sensors[TOF_SENSOR_LEFT]);
	APP_TOF_TaskSensor(&tof_sensors[TOF_SENSOR_RIGHT]);
	APP_TOF_TaskSensor(&tof_sensors[TOF_SENSOR_REAR]);
}

uint16_t APP_TOF_GetLeftMM(void)
{
	return tof_sensors[TOF_SENSOR_LEFT].mm;
}

uint16_t APP_TOF_GetRightMM(void)
{
	return tof_sensors[TOF_SENSOR_RIGHT].mm;
}

uint16_t APP_TOF_GetRearMM(void)
{
	return tof_sensors[TOF_SENSOR_REAR].mm;
}

bool APP_TOF_LeftValid(void)
{
	return tof_sensors[TOF_SENSOR_LEFT].valid;
}

bool APP_TOF_RightValid(void)
{
	return tof_sensors[TOF_SENSOR_RIGHT].valid;
}

bool APP_TOF_RearValid(void)
{
	return tof_sensors[TOF_SENSOR_REAR].valid;
}

uint8_t APP_TOF_GetI2CPresenceMask(void)
{
	return tof_i2c_presence_mask;
}

uint8_t APP_TOF_GetLeftInitStatus(void)
{
	return tof_init_status[TOF_SENSOR_LEFT];
}

uint8_t APP_TOF_GetRightInitStatus(void)
{
	return tof_init_status[TOF_SENSOR_RIGHT];
}

uint8_t APP_TOF_GetRearInitStatus(void)
{
	return tof_init_status[TOF_SENSOR_REAR];
}

uint8_t APP_TOF_GetLeftFailStage(void)
{
	return tof_fail_stage[TOF_SENSOR_LEFT];
}

uint8_t APP_TOF_GetRightFailStage(void)
{
	return tof_fail_stage[TOF_SENSOR_RIGHT];
}

uint8_t APP_TOF_GetRearFailStage(void)
{
	return tof_fail_stage[TOF_SENSOR_REAR];
}
