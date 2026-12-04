// Shapes of the data the backend sends. Only used by VS Code to check the code.

/**
 * @typedef {{ username: string, role: string }} User
 *
 * @typedef {{
 *   machine_id: string,
 *   machine_type?: string,
 *   ts?: string,
 *   state: string,
 *   power_w?: number,
 *   is_estop_pressed?: boolean,
 *   is_product_detected?: boolean,
 *   zone_temps_c?: number[] | null,
 *   setpoint_c?: number | null,
 *   recipe?: string | null,
 *   belt_speed_pct?: number | null,
 *   pressure_bar?: number | null,
 *   oil_temp_c?: number | null,
 *   oil_level_pct?: number | null,
 *   flow_l_min?: number | null,
 *   vibration_mm_s?: number | null,
 *   ai?: AiAdvice | null,
 * }} MachineStatus
 *
 * AI sleep advice for a conveyor. chance_pct is the chance that no product comes in the next horizon_s
 * seconds, null while the belt has not seen enough products yet. horizon_s comes from the trained model.
 * @typedef {{ is_advised: boolean, chance_pct: number | null, horizon_s: number | null }} AiAdvice
 *
 * @typedef {{
 *   machine_id: string,
 *   machine_type: string,
 *   is_offline: boolean,
 *   status: MachineStatus | null,
 * }} Machine
 *
 * @typedef {{
 *   id: number,
 *   machine_id: string,
 *   type: string,
 *   message: string,
 *   started_at: string,
 *   solved_at: string | null,
 * }} Alert
 *
 * @typedef {{
 *   machine_id: string,
 *   energy_kwh: number,
 *   cost_eur: number,
 *   co2_kg: number,
 *   wasted_kwh: number,
 *   saved_kwh: number,
 *   time_in_state_s: Record<string, number>,
 * }} DaySummary
 *
 * @typedef {DaySummary & {
 *   products_per_min: number,
 *   seconds_since_product_s: number | null,
 *   zone_temps_c?: number[] | null,
 *   setpoint_c?: number | null,
 *   recipe?: string | null,
 * }} MachineToday
 *
 * @typedef {{
 *   period: string,
 *   machine_id: string,
 *   energy_kwh: number,
 *   cost_eur: number,
 *   co2_kg: number,
 *   wasted_kwh: number,
 *   saved_kwh: number,
 *   saved_eur: number,
 *   saved_co2_kg: number,
 * }} HistoryRow
 *
 * @typedef {{ ts: string, state: string, power_w: number }} Reading
 *
 * @typedef {{ id: number, ts: string, username: string, machine_id: string, action: string, result: string }} AuditEntry
 *
 * @typedef {{
 *   machine_id: string,
 *   days_used: number,
 *   saved_kwh_per_day: number | null,
 *   saved_kwh_per_year: number | null,
 *   savings_eur_per_year: number | null,
 * }} Savings
 *
 * @typedef {{ price_eur_per_kwh: number, co2_kg_per_kwh: number }} Settings
 */

export {}
