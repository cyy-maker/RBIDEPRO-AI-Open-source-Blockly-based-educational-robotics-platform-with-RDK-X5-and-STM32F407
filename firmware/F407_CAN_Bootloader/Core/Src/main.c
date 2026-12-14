#include "main.h"
#include <stddef.h>
#include <stdint.h>

#define BOOTLOADER_BASE 0x08000000UL
#define BOOTLOADER_SIZE 0x00010000UL
#define APP_BASE (BOOTLOADER_BASE + BOOTLOADER_SIZE)
#define FLASH_END 0x08080000UL
#define SRAM_BASE_ADDR 0x20000000UL
#define SRAM_END_ADDR 0x20020000UL

#define CAN_ID_CMD 0x700U
#define CAN_ID_DATA 0x701U
#define CAN_ID_ACK 0x702U
#define CAN_ID_STATUS 0x703U

#define CMD_PING_BOOT 0x01U
#define CMD_START_UPDATE 0x02U
#define CMD_COMMIT 0x03U
#define CMD_RUN_APP 0x04U
#define CMD_ABORT 0x05U
#define CMD_DATA 0x10U

#define STATUS_OK 0x00U
#define STATUS_ERROR 0x01U
#define STATUS_BAD_SIZE 0x02U
#define STATUS_BAD_CRC 0x03U
#define STATUS_BAD_SEQ 0x04U
#define STATUS_FLASH_ERROR 0x05U

CAN_HandleTypeDef hcan1;

static uint32_t expected_size = 0U;
static uint32_t expected_crc = 0U;
static uint32_t running_crc = 0xFFFFFFFFUL;
static uint32_t written_size = 0U;
static uint32_t write_addr = APP_BASE;
static uint16_t expected_seq = 0U;
static uint8_t update_active = 0U;
static uint8_t word_buf[4] = {0xFFU, 0xFFU, 0xFFU, 0xFFU};
static uint8_t word_len = 0U;
static uint32_t deferred_first_word = 0xFFFFFFFFUL;
static uint8_t first_word_pending = 0U;

static void SystemClock_Config(void);
static void MX_CAN1_Init(void);
static void CAN_Config(void);
static void CAN_Send(uint32_t std_id, const uint8_t *data, uint8_t dlc);
static uint8_t CAN_Receive(CAN_RxHeaderTypeDef *header, uint8_t *data, uint32_t timeout_ms);
static void SendAck(uint8_t cmd, uint8_t status, uint16_t seq, uint32_t value);
static uint8_t AppIsValid(void);
static void JumpToApp(void);
static uint8_t EraseAppFlash(void);
static uint8_t FlashWriteWord(uint32_t address, uint32_t value);
static uint8_t FlushWordBuffer(void);
static uint32_t Crc32Update(uint32_t crc, uint8_t data);
static uint8_t HandleCommand(const uint8_t *data, uint8_t dlc);
static uint8_t HandleData(const uint8_t *data, uint8_t dlc);
static void ResetUpdateState(void);

int main(void)
{
  uint32_t start_tick;
  uint8_t stay_in_bootloader = 0U;

  HAL_Init();
  SystemClock_Config();
  MX_CAN1_Init();
  CAN_Config();

  start_tick = HAL_GetTick();
  while ((uint32_t)(HAL_GetTick() - start_tick) < 3000U)
  {
    CAN_RxHeaderTypeDef header;
    uint8_t data[8];

    if (CAN_Receive(&header, data, 10U) == 0U)
    {
      continue;
    }

    if ((header.IDE == CAN_ID_STD) && (header.StdId == CAN_ID_CMD))
    {
      stay_in_bootloader = 1U;
      if (HandleCommand(data, header.DLC) != 0U)
      {
        break;
      }
    }
  }

  if ((stay_in_bootloader == 0U) && (AppIsValid() != 0U))
  {
    JumpToApp();
  }

  while (1)
  {
    CAN_RxHeaderTypeDef header;
    uint8_t data[8];

    if (CAN_Receive(&header, data, 100U) == 0U)
    {
      continue;
    }

    if (header.IDE != CAN_ID_STD)
    {
      continue;
    }

    if (header.StdId == CAN_ID_CMD)
    {
      (void)HandleCommand(data, header.DLC);
    }
    else if (header.StdId == CAN_ID_DATA)
    {
      (void)HandleData(data, header.DLC);
    }
  }
}

static void SystemClock_Config(void)
{
  RCC_OscInitTypeDef RCC_OscInitStruct = {0};
  RCC_ClkInitTypeDef RCC_ClkInitStruct = {0};

  __HAL_RCC_PWR_CLK_ENABLE();
  __HAL_PWR_VOLTAGESCALING_CONFIG(PWR_REGULATOR_VOLTAGE_SCALE1);

  RCC_OscInitStruct.OscillatorType = RCC_OSCILLATORTYPE_HSE;
  RCC_OscInitStruct.HSEState = RCC_HSE_ON;
  RCC_OscInitStruct.PLL.PLLState = RCC_PLL_ON;
  RCC_OscInitStruct.PLL.PLLSource = RCC_PLLSOURCE_HSE;
  RCC_OscInitStruct.PLL.PLLM = 8;
  RCC_OscInitStruct.PLL.PLLN = 336;
  RCC_OscInitStruct.PLL.PLLP = RCC_PLLP_DIV2;
  RCC_OscInitStruct.PLL.PLLQ = 4;
  if (HAL_RCC_OscConfig(&RCC_OscInitStruct) != HAL_OK)
  {
    Error_Handler();
  }

  RCC_ClkInitStruct.ClockType = RCC_CLOCKTYPE_HCLK | RCC_CLOCKTYPE_SYSCLK |
                                RCC_CLOCKTYPE_PCLK1 | RCC_CLOCKTYPE_PCLK2;
  RCC_ClkInitStruct.SYSCLKSource = RCC_SYSCLKSOURCE_PLLCLK;
  RCC_ClkInitStruct.AHBCLKDivider = RCC_SYSCLK_DIV1;
  RCC_ClkInitStruct.APB1CLKDivider = RCC_HCLK_DIV4;
  RCC_ClkInitStruct.APB2CLKDivider = RCC_HCLK_DIV2;

  if (HAL_RCC_ClockConfig(&RCC_ClkInitStruct, FLASH_LATENCY_5) != HAL_OK)
  {
    Error_Handler();
  }
}

static void MX_CAN1_Init(void)
{
  hcan1.Instance = CAN1;
  hcan1.Init.Prescaler = 6;
  hcan1.Init.Mode = CAN_MODE_NORMAL;
  hcan1.Init.SyncJumpWidth = CAN_SJW_1TQ;
  hcan1.Init.TimeSeg1 = CAN_BS1_11TQ;
  hcan1.Init.TimeSeg2 = CAN_BS2_2TQ;
  hcan1.Init.TimeTriggeredMode = DISABLE;
  hcan1.Init.AutoBusOff = ENABLE;
  hcan1.Init.AutoWakeUp = DISABLE;
  hcan1.Init.AutoRetransmission = ENABLE;
  hcan1.Init.ReceiveFifoLocked = DISABLE;
  hcan1.Init.TransmitFifoPriority = DISABLE;
  if (HAL_CAN_Init(&hcan1) != HAL_OK)
  {
    Error_Handler();
  }
}

static void CAN_Config(void)
{
  CAN_FilterTypeDef filter = {0};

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
    Error_Handler();
  }

  if (HAL_CAN_Start(&hcan1) != HAL_OK)
  {
    Error_Handler();
  }
}

static void CAN_Send(uint32_t std_id, const uint8_t *data, uint8_t dlc)
{
  CAN_TxHeaderTypeDef header;
  uint32_t mailbox;

  header.StdId = std_id;
  header.ExtId = 0U;
  header.IDE = CAN_ID_STD;
  header.RTR = CAN_RTR_DATA;
  header.DLC = dlc;
  header.TransmitGlobalTime = DISABLE;

  (void)HAL_CAN_AddTxMessage(&hcan1, &header, (uint8_t *)data, &mailbox);
}

static uint8_t CAN_Receive(CAN_RxHeaderTypeDef *header, uint8_t *data, uint32_t timeout_ms)
{
  uint32_t start = HAL_GetTick();

  while ((uint32_t)(HAL_GetTick() - start) < timeout_ms)
  {
    if (HAL_CAN_GetRxFifoFillLevel(&hcan1, CAN_RX_FIFO0) > 0U)
    {
      if (HAL_CAN_GetRxMessage(&hcan1, CAN_RX_FIFO0, header, data) == HAL_OK)
      {
        return 1U;
      }
    }
  }

  return 0U;
}

static void SendAck(uint8_t cmd, uint8_t status, uint16_t seq, uint32_t value)
{
  uint8_t data[8];

  data[0] = cmd;
  data[1] = status;
  data[2] = (uint8_t)(seq & 0xFFU);
  data[3] = (uint8_t)(seq >> 8U);
  data[4] = (uint8_t)(value & 0xFFU);
  data[5] = (uint8_t)((value >> 8U) & 0xFFU);
  data[6] = (uint8_t)((value >> 16U) & 0xFFU);
  data[7] = (uint8_t)((value >> 24U) & 0xFFU);

  CAN_Send(CAN_ID_ACK, data, 8U);
}

static uint8_t AppIsValid(void)
{
  uint32_t stack = *(uint32_t *)APP_BASE;
  uint32_t reset = *(uint32_t *)(APP_BASE + 4UL);

  if ((stack < SRAM_BASE_ADDR) || (stack > SRAM_END_ADDR))
  {
    return 0U;
  }

  if ((reset < APP_BASE) || (reset >= FLASH_END) || ((reset & 0x1U) == 0U))
  {
    return 0U;
  }

  return 1U;
}

static void JumpToApp(void)
{
  uint32_t app_stack = *(uint32_t *)APP_BASE;
  uint32_t app_reset = *(uint32_t *)(APP_BASE + 4UL);
  void (*app_entry)(void) = (void (*)(void))app_reset;

  __disable_irq();
  (void)HAL_CAN_Stop(&hcan1);
  (void)HAL_CAN_DeInit(&hcan1);
  SysTick->CTRL = 0U;
  SysTick->LOAD = 0U;
  SysTick->VAL = 0U;

  for (uint32_t i = 0U; i < 8U; i++)
  {
    NVIC->ICER[i] = 0xFFFFFFFFUL;
    NVIC->ICPR[i] = 0xFFFFFFFFUL;
  }

  SCB->VTOR = APP_BASE;
  __DSB();
  __ISB();
  __set_MSP(app_stack);
  app_entry();
}

static uint8_t EraseAppFlash(void)
{
  FLASH_EraseInitTypeDef erase = {0};
  uint32_t sector_error = 0U;

  HAL_FLASH_Unlock();

  erase.TypeErase = FLASH_TYPEERASE_SECTORS;
  erase.Sector = FLASH_SECTOR_4;
  erase.NbSectors = 4U;
  erase.VoltageRange = FLASH_VOLTAGE_RANGE_3;

  if (HAL_FLASHEx_Erase(&erase, &sector_error) != HAL_OK)
  {
    HAL_FLASH_Lock();
    return 0U;
  }

  return 1U;
}

static uint8_t FlashWriteWord(uint32_t address, uint32_t value)
{
  if ((address < APP_BASE) || ((address + 4UL) > FLASH_END))
  {
    return 0U;
  }

  if (HAL_FLASH_Program(FLASH_TYPEPROGRAM_WORD, address, (uint64_t)value) != HAL_OK)
  {
    return 0U;
  }

  return 1U;
}

static uint8_t FlushWordBuffer(void)
{
  uint32_t value;

  if (word_len == 0U)
  {
    return 1U;
  }

  while (word_len < 4U)
  {
    word_buf[word_len++] = 0xFFU;
  }

  value = (uint32_t)word_buf[0] |
          ((uint32_t)word_buf[1] << 8U) |
          ((uint32_t)word_buf[2] << 16U) |
          ((uint32_t)word_buf[3] << 24U);

  if (write_addr == APP_BASE)
  {
    deferred_first_word = value;
    first_word_pending = 1U;
  }
  else if (FlashWriteWord(write_addr, value) == 0U)
  {
    return 0U;
  }

  write_addr += 4UL;
  word_len = 0U;
  return 1U;
}

static uint32_t Crc32Update(uint32_t crc, uint8_t data)
{
  crc ^= data;
  for (uint8_t i = 0U; i < 8U; i++)
  {
    if ((crc & 1U) != 0U)
    {
      crc = (crc >> 1U) ^ 0xEDB88320UL;
    }
    else
    {
      crc >>= 1U;
    }
  }
  return crc;
}

static uint8_t HandleCommand(const uint8_t *data, uint8_t dlc)
{
  uint8_t cmd;
  uint32_t final_crc;

  if (dlc == 0U)
  {
    return 0U;
  }

  cmd = data[0];
  if (cmd == CMD_PING_BOOT)
  {
    SendAck(CMD_PING_BOOT, STATUS_OK, 0U, APP_BASE);
    return 0U;
  }

  if ((cmd == CMD_START_UPDATE) && (dlc == 8U))
  {
    uint32_t size = (uint32_t)data[1] |
                    ((uint32_t)data[2] << 8U) |
                    ((uint32_t)data[3] << 16U);
    uint32_t crc = (uint32_t)data[4] |
                   ((uint32_t)data[5] << 8U) |
                   ((uint32_t)data[6] << 16U) |
                   ((uint32_t)data[7] << 24U);

    ResetUpdateState();
    if ((size < 8U) || (size > (FLASH_END - APP_BASE)))
    {
      SendAck(CMD_START_UPDATE, STATUS_BAD_SIZE, 0U, size);
      return 0U;
    }

    expected_size = size;
    expected_crc = crc;
    if (EraseAppFlash() == 0U)
    {
      SendAck(CMD_START_UPDATE, STATUS_FLASH_ERROR, 0U, 0U);
      return 0U;
    }

    update_active = 1U;
    SendAck(CMD_START_UPDATE, STATUS_OK, 0U, expected_size);
    return 1U;
  }

  if (cmd == CMD_COMMIT)
  {
    if ((update_active == 0U) || (written_size != expected_size))
    {
      SendAck(CMD_COMMIT, STATUS_ERROR, expected_seq, written_size);
      return 0U;
    }

    if (FlushWordBuffer() == 0U)
    {
      HAL_FLASH_Lock();
      SendAck(CMD_COMMIT, STATUS_FLASH_ERROR, expected_seq, written_size);
      return 0U;
    }

    final_crc = running_crc ^ 0xFFFFFFFFUL;
    if (final_crc != expected_crc)
    {
      HAL_FLASH_Lock();
      update_active = 0U;
      SendAck(CMD_COMMIT, STATUS_BAD_CRC, expected_seq, final_crc);
      return 0U;
    }

    if ((first_word_pending == 0U) || (FlashWriteWord(APP_BASE, deferred_first_word) == 0U))
    {
      HAL_FLASH_Lock();
      update_active = 0U;
      SendAck(CMD_COMMIT, STATUS_FLASH_ERROR, expected_seq, written_size);
      return 0U;
    }

    HAL_FLASH_Lock();
    update_active = 0U;
    SendAck(CMD_COMMIT, STATUS_OK, expected_seq, final_crc);
    return 0U;
  }

  if (cmd == CMD_RUN_APP)
  {
    SendAck(CMD_RUN_APP, AppIsValid() ? STATUS_OK : STATUS_ERROR, 0U, APP_BASE);
    HAL_Delay(20U);
    if (AppIsValid() != 0U)
    {
      JumpToApp();
    }
    return 0U;
  }

  if (cmd == CMD_ABORT)
  {
    HAL_FLASH_Lock();
    ResetUpdateState();
    SendAck(CMD_ABORT, STATUS_OK, 0U, 0U);
    return 0U;
  }

  SendAck(cmd, STATUS_ERROR, 0U, 0U);
  return 0U;
}

static uint8_t HandleData(const uint8_t *data, uint8_t dlc)
{
  uint16_t seq;

  if ((update_active == 0U) || (dlc != 8U))
  {
    SendAck(CMD_DATA, STATUS_ERROR, expected_seq, written_size);
    return 0U;
  }

  seq = (uint16_t)data[0] | ((uint16_t)data[1] << 8U);
  if (seq != expected_seq)
  {
    SendAck(CMD_DATA, STATUS_BAD_SEQ, expected_seq, written_size);
    return 0U;
  }

  for (uint8_t i = 2U; i < 8U; i++)
  {
    if (written_size < expected_size)
    {
      uint8_t b = data[i];
      running_crc = Crc32Update(running_crc, b);
      word_buf[word_len++] = b;
      written_size++;

      if (word_len == 4U)
      {
        if (FlushWordBuffer() == 0U)
        {
          HAL_FLASH_Lock();
          update_active = 0U;
          SendAck(CMD_DATA, STATUS_FLASH_ERROR, seq, written_size);
          return 0U;
        }
      }
    }
  }

  SendAck(CMD_DATA, STATUS_OK, seq, written_size);
  expected_seq++;
  return 1U;
}

static void ResetUpdateState(void)
{
  expected_size = 0U;
  expected_crc = 0U;
  running_crc = 0xFFFFFFFFUL;
  written_size = 0U;
  write_addr = APP_BASE;
  expected_seq = 0U;
  update_active = 0U;
  word_len = 0U;
  word_buf[0] = 0xFFU;
  word_buf[1] = 0xFFU;
  word_buf[2] = 0xFFU;
  word_buf[3] = 0xFFU;
  deferred_first_word = 0xFFFFFFFFUL;
  first_word_pending = 0U;
}

void Error_Handler(void)
{
  __disable_irq();
  while (1)
  {
  }
}
