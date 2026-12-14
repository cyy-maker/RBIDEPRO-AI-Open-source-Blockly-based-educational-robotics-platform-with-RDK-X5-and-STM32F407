#include "app_i2c_probe.h"

#include "main.h"

extern I2C_HandleTypeDef hi2c1;

volatile uint8_t i2c_found_count = 0U;
volatile uint8_t i2c_first_addr = 0xFFU;
volatile uint8_t i2c_found_addrs[8] = {0U};
volatile uint32_t i2c_scan_error_count = 0U;

void AppI2CProbe_Init(void)
{
  uint8_t addr;

  i2c_found_count = 0U;
  i2c_first_addr = 0xFFU;
  i2c_scan_error_count = 0U;

  for (addr = 0U; addr < 8U; addr++)
  {
    i2c_found_addrs[addr] = 0U;
  }

  for (addr = 0x08U; addr <= 0x77U; addr++)
  {
    HAL_StatusTypeDef status;

    status = HAL_I2C_IsDeviceReady(&hi2c1, (uint16_t)(addr << 1U), 2U, 5U);
    if (status == HAL_OK)
    {
      if (i2c_found_count == 0U)
      {
        i2c_first_addr = addr;
      }

      if (i2c_found_count < 8U)
      {
        i2c_found_addrs[i2c_found_count] = addr;
      }

      i2c_found_count++;
    }
    else if ((HAL_I2C_GetError(&hi2c1) & HAL_I2C_ERROR_AF) == 0U)
    {
      i2c_scan_error_count++;
    }
  }
}
