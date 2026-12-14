#include "app_can.h"

#include "app_i2c_probe.h"
#include "app_motor_uart.h"
#include "app_tof.h"
#include "main.h"

extern CAN_HandleTypeDef hcan1;

#define APP_CAN_TOF_STATUS_ID 0x130U
#define APP_CAN_TOF_STATUS_PERIOD_MS 100U
#define APP_CAN_TOF_DIAG_ID 0x131U
#define APP_CAN_TOF_DIAG_PERIOD_MS 500U
#define APP_CAN_BOOTLOADER_CMD_ID 0x710U
#define APP_CAN_BOOTLOADER_ACK_ID 0x711U

volatile uint32_t can_rx_count = 0U;
volatile uint32_t can_ping_count = 0U;
volatile uint32_t can_tx_count = 0U;
volatile uint32_t can_error_count = 0U;
volatile uint32_t can_last_error = 0U;

static uint8_t can_started = 0U;
static uint32_t can_tof_last_tx_tick = 0U;
static uint32_t can_tof_diag_last_tx_tick = 0U;
static uint8_t can_tof_sequence = 0U;
static uint8_t can_tof_diag_sequence = 0U;
static volatile uint8_t can_bootloader_reset_requested = 0U;

static void AppCAN_RecordError(void)
{
  can_error_count++;
  can_last_error = HAL_CAN_GetError(&hcan1);
}

static void AppCAN_Send(uint32_t std_id, const uint8_t *data, uint8_t dlc)
{
  CAN_TxHeaderTypeDef tx_header;
  uint32_t tx_mailbox;

  tx_header.StdId = std_id;
  tx_header.ExtId = 0U;
  tx_header.IDE = CAN_ID_STD;
  tx_header.RTR = CAN_RTR_DATA;
  tx_header.DLC = dlc;
  tx_header.TransmitGlobalTime = DISABLE;

  if (HAL_CAN_AddTxMessage(&hcan1, &tx_header, (uint8_t *)data, &tx_mailbox) == HAL_OK)
  {
    can_tx_count++;
  }
  else
  {
    AppCAN_RecordError();
  }
}

static int16_t AppCAN_ParseI16BE(const uint8_t *data)
{
  uint16_t raw;

  raw = (uint16_t)(((uint16_t)data[0] << 8U) | (uint16_t)data[1]);
  if ((raw & 0x8000U) != 0U)
  {
    return (int16_t)((int32_t)raw - 65536L);
  }

  return (int16_t)raw;
}

static void AppCAN_PutU16BE(uint8_t *data, uint16_t value)
{
  data[0] = (uint8_t)(value >> 8U);
  data[1] = (uint8_t)(value & 0xFFU);
}

/* 0x130：左、右、后三个 uint16 大端毫米值；byte6 为有效位，byte7 为序号。
 * 0x130: three big-endian uint16 mm values; byte 6 validity mask, byte 7 sequence. */
static void AppCAN_SendToFStatus(void)
{
  uint8_t tx_data[8];
  uint8_t valid_mask = 0U;

  AppCAN_PutU16BE(&tx_data[0], APP_TOF_GetLeftMM());
  AppCAN_PutU16BE(&tx_data[2], APP_TOF_GetRightMM());
  AppCAN_PutU16BE(&tx_data[4], APP_TOF_GetRearMM());

  if (APP_TOF_LeftValid())
  {
    valid_mask |= 0x01U;
  }
  if (APP_TOF_RightValid())
  {
    valid_mask |= 0x02U;
  }
  if (APP_TOF_RearValid())
  {
    valid_mask |= 0x04U;
  }

  tx_data[6] = valid_mask;
  tx_data[7] = can_tof_sequence++;

  AppCAN_Send(APP_CAN_TOF_STATUS_ID, tx_data, 8U);
}

/* 0x131：存在掩码、三路初始化及失败阶段、序号；不等同于测距有效掩码。
 * 0x131: presence mask, per-sensor init/failure stage and sequence; not a range-valid mask. */
static void AppCAN_SendToFDiag(void)
{
  uint8_t tx_data[8];

  tx_data[0] = APP_TOF_GetI2CPresenceMask();
  tx_data[1] = APP_TOF_GetLeftInitStatus();
  tx_data[2] = APP_TOF_GetLeftFailStage();
  tx_data[3] = APP_TOF_GetRightInitStatus();
  tx_data[4] = APP_TOF_GetRightFailStage();
  tx_data[5] = APP_TOF_GetRearInitStatus();
  tx_data[6] = APP_TOF_GetRearFailStage();
  tx_data[7] = can_tof_diag_sequence++;

  AppCAN_Send(APP_CAN_TOF_DIAG_ID, tx_data, 8U);
}

void AppCAN_SendMotorDriverStatus(uint16_t battery_raw_low16)
{
  const uint8_t motor_status_data[4] = {
    0xC0U,
    0x01U,
    (uint8_t)(battery_raw_low16 >> 8U),
    (uint8_t)(battery_raw_low16 & 0xFFU)
  };

  AppCAN_Send(0x121U, motor_status_data, 4U);
}

void AppCAN_Init(void)
{
  CAN_FilterTypeDef filter;
  uint32_t notifications;
  uint8_t start_ok = 0U;
  uint8_t notifications_ok = 0U;

  can_started = 0U;

  filter.FilterBank = 0U;
  filter.FilterMode = CAN_FILTERMODE_IDMASK;
  filter.FilterScale = CAN_FILTERSCALE_32BIT;
  filter.FilterIdHigh = 0U;
  filter.FilterIdLow = 0U;
  filter.FilterMaskIdHigh = 0U;
  filter.FilterMaskIdLow = 0U;
  filter.FilterFIFOAssignment = CAN_RX_FIFO0;
  filter.FilterActivation = ENABLE;
  filter.SlaveStartFilterBank = 14U;

  if (HAL_CAN_ConfigFilter(&hcan1, &filter) != HAL_OK)
  {
    AppCAN_RecordError();
  }

  if (HAL_CAN_Start(&hcan1) != HAL_OK)
  {
    AppCAN_RecordError();
  }
  else
  {
    start_ok = 1U;
  }

  notifications = CAN_IT_RX_FIFO0_MSG_PENDING |
                  CAN_IT_ERROR_WARNING |
                  CAN_IT_ERROR_PASSIVE |
                  CAN_IT_BUSOFF |
                  CAN_IT_LAST_ERROR_CODE |
                  CAN_IT_ERROR;
  if (HAL_CAN_ActivateNotification(&hcan1, notifications) != HAL_OK)
  {
    AppCAN_RecordError();
  }
  else
  {
    notifications_ok = 1U;
  }

  if ((start_ok != 0U) && (notifications_ok != 0U))
  {
    can_started = 1U;
    can_tof_last_tx_tick = HAL_GetTick();
    can_tof_diag_last_tx_tick = can_tof_last_tx_tick;
  }
}

/* 周期任务根据 HAL tick 调度发送；邮箱不可用时不阻塞主循环。
 * Schedule periodic frames using HAL ticks; do not block the main loop on a busy mailbox. */
void AppCAN_Task(void)
{
  uint32_t now;

  if (can_started == 0U)
  {
    return;
  }

  if (HAL_CAN_GetState(&hcan1) != HAL_CAN_STATE_LISTENING)
  {
    return;
  }

  if (can_bootloader_reset_requested != 0U)
  {
    if (HAL_CAN_GetTxMailboxesFreeLevel(&hcan1) == 3U)
    {
      HAL_Delay(10U);
      NVIC_SystemReset();
    }
    return;
  }

  now = HAL_GetTick();
  if ((uint32_t)(now - can_tof_last_tx_tick) >= APP_CAN_TOF_STATUS_PERIOD_MS)
  {
    can_tof_last_tx_tick = now;
    if (HAL_CAN_GetTxMailboxesFreeLevel(&hcan1) != 0U)
    {
      AppCAN_SendToFStatus();
    }
  }

  if ((uint32_t)(now - can_tof_diag_last_tx_tick) >= APP_CAN_TOF_DIAG_PERIOD_MS)
  {
    can_tof_diag_last_tx_tick = now;
    if (HAL_CAN_GetTxMailboxesFreeLevel(&hcan1) != 0U)
    {
      AppCAN_SendToFDiag();
    }
  }
}

/* 在接收回调中按标准帧 ID 与 DLC 分派，协议变更须与 RDK 端同步。
 * Dispatch by standard frame ID and DLC; keep the RDK protocol in sync. */
void HAL_CAN_RxFifo0MsgPendingCallback(CAN_HandleTypeDef *hcan)
{
  CAN_RxHeaderTypeDef rx_header;
  uint8_t rx_data[8];

  if (hcan != &hcan1)
  {
    return;
  }

  if (HAL_CAN_GetRxMessage(&hcan1, CAN_RX_FIFO0, &rx_header, rx_data) != HAL_OK)
  {
    AppCAN_RecordError();
    return;
  }

  can_rx_count++;

  if ((rx_header.IDE == CAN_ID_STD) &&
      (rx_header.StdId == 0x100U) &&
      (rx_header.DLC == 2U) &&
      (rx_data[0] == 0xA5U) &&
      (rx_data[1] == 0x01U))
  {
    const uint8_t pong_data[4] = {0x5AU, 0x01U, 0x00U, 0x01U};

    can_ping_count++;
    AppCAN_Send(0x101U, pong_data, 4U);
  }
  else if ((rx_header.IDE == CAN_ID_STD) &&
           (rx_header.StdId == APP_CAN_BOOTLOADER_CMD_ID) &&
           (rx_header.DLC == 8U) &&
           (rx_data[0] == 0x48U) &&
           (rx_data[1] == 0x47U) &&
           (rx_data[2] == 0x46U) &&
           (rx_data[3] == 0x34U) &&
           (rx_data[4] == 0x4FU) &&
           (rx_data[5] == 0x54U) &&
           (rx_data[6] == 0x41U) &&
           (rx_data[7] == 0x01U))
  {
    const uint8_t boot_ack_data[8] = {0x48U, 0x47U, 0xF4U, 0x01U, 0U, 0U, 0U, 0U};

    AppCAN_Send(APP_CAN_BOOTLOADER_ACK_ID, boot_ack_data, 8U);
    can_bootloader_reset_requested = 1U;
  }
  else if ((rx_header.IDE == CAN_ID_STD) &&
           (rx_header.StdId == 0x110U) &&
           (rx_header.DLC == 2U) &&
           (rx_data[0] == 0xB0U) &&
           (rx_data[1] == 0x01U))
  {
    const uint8_t i2c_status_data[4] = {
      0xB0U,
      0x01U,
      i2c_found_count,
      i2c_first_addr
    };

    AppCAN_Send(0x111U, i2c_status_data, 4U);
  }
  else if ((rx_header.IDE == CAN_ID_STD) &&
           (rx_header.StdId == 0x120U) &&
           (rx_header.DLC == 2U) &&
           (rx_data[0] == 0xC0U) &&
           (rx_data[1] == 0x01U))
  {
    MotorUART_RequestBatteryQuery();
  }
  else if ((rx_header.IDE == CAN_ID_STD) &&
           (rx_header.StdId == 0x200U) &&
           (rx_header.DLC == 8U))
  {
    MotorUART_RequestPWM(AppCAN_ParseI16BE(&rx_data[0]),
                         AppCAN_ParseI16BE(&rx_data[2]),
                         AppCAN_ParseI16BE(&rx_data[4]),
                         AppCAN_ParseI16BE(&rx_data[6]));
  }
  else if ((rx_header.IDE == CAN_ID_STD) &&
           (rx_header.StdId == 0x201U) &&
           (rx_header.DLC == 8U))
  {
    MotorUART_RequestSpeed(AppCAN_ParseI16BE(&rx_data[0]),
                           AppCAN_ParseI16BE(&rx_data[2]),
                           AppCAN_ParseI16BE(&rx_data[4]),
                           AppCAN_ParseI16BE(&rx_data[6]));
  }
  else if ((rx_header.IDE == CAN_ID_STD) &&
           (rx_header.StdId == 0x202U))
  {
    MotorUART_RequestStop();
  }
}

void HAL_CAN_ErrorCallback(CAN_HandleTypeDef *hcan)
{
  if (hcan != &hcan1)
  {
    return;
  }

  AppCAN_RecordError();
}
