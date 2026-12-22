# Greenhouse Guardian: Testing

## Unit tests

### TC-01: Moisture threshold opens the valve
- **Requirement:** FR-02
- **Steps:** Send the controller a soil moisture reading of 25 percent.
- **Expected result:** The valve state changes to open.

### TC-02: Reading format is valid
- **Requirement:** FR-01
- **Steps:** Create a reading and convert it to JSON.
- **Expected result:** The JSON contains temperature, moisture and a timestamp.

## Integration tests

| Test ID | Description | Requirement | Expected result |
|---|---|---|---|
| TC-03 | A published reading appears in the database | FR-01 | One new row within 5 seconds |
| TC-04 | High temperature sends an email | FR-03 | The grower receives one email |
| TC-05 | Old readings are archived | FR-09 | Readings older than one year are moved |

## Performance tests

### TC-06: Dashboard shows readings quickly
- **Requirement:** NFR-01
- **Expected result:** A new reading is visible within 2 seconds.

## Hardware tests

### TC-07: Valve closes on power loss
- **Steps:** Cut the power on the physical board while the valve is open.
- **Expected result:** The valve closes within 1 second.

## Manual checks

- Look at the dashboard on a phone and confirm visually that charts are readable.

## Existing tests

```javascript
test("rejects a negative moisture value", () => {
  expect(() => parseReading({ moisture: -1 })).toThrow();
});
```

## Edge cases

- The sensor sends the same reading twice.
- The network is offline for one hour.
