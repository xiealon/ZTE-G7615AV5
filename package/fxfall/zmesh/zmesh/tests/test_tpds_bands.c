/* SPDX-License-Identifier: GPL-2.0-only */
/*
 * test_tpds_bands.c — wireless JSON pushed to TP-Link REs: with dual-band
 * unification off, TP smart connect (wlan_bs) is switched off (also when 5G
 * has the 2.4G values) and wlan_host_5g carries the 5G SSID/key; with it on
 * the output is the single-SSID layout.
 */
#include "../src/modules/proto_tplink_tpds.c"

#include <assert.h>
#include <stdio.h>

static char g_buf[4096];

static void parse_wlan(struct zmesh_node_ir *nd, const char *json)
{
	struct tp_jval root;

	memset(&root, 0, sizeof(root));
	assert(tp_js_parse(json, json + strlen(json), &root, 0) != NULL);
	tp_parse_wlan_json(nd, &root);
}

/* Only the given fields go out, what the node cannot do is refused */
static void test_radio_actions(void)
{
	struct zmesh_action_ir a;
	char rid[16], js[192];

#define BUILD() tp_build_radio_json(&a, rid, sizeof(rid), js, sizeof(js))
	memset(&a, 0, sizeof(a));
	a.kind = ZMESH_ACT_RADIO_CFG;
	a.band = 1U;
	assert(BUILD() == ZMESH_ERR_INVAL);
	(void)snprintf(a.htmode, sizeof(a.htmode), "HE80");
	a.set = ZMESH_SET_HTMODE;
	assert(BUILD() == ZMESH_OK && strcmp(rid, "rcfg_5g") == 0);
	assert(strcmp(js, "{\"method\":\"set\",\"wireless\":{\"wlan_host_5g\":{\"bandwidth\":\"3\"}}}") == 0);
	a.set |= ZMESH_SET_CHANNEL;
	assert(BUILD() == ZMESH_OK && strstr(js, "{\"channel\":\"0\",\"bandwidth\":\"3\"}") != NULL);
	/* The width must fit the channel, the node reports no table to ask */
	a.channel = 100U;
	assert(BUILD() == ZMESH_OK);
	a.channel = 165U;
	assert(BUILD() == ZMESH_ERR_MODE);
	(void)snprintf(a.htmode, sizeof(a.htmode), "HE160");
	a.channel = 149U;
	assert(BUILD() == ZMESH_ERR_MODE);
	a.channel = 0U;
	a.set |= ZMESH_SET_DISABLED;
	assert(BUILD() == ZMESH_ERR_UNSUPPORTED);
	a.set = ZMESH_SET_CHANNEL;
	a.subband = 1U;
	assert(BUILD() == ZMESH_ERR_UNSUPPORTED);
	a.subband = 0U;
	a.channel = 37U;
	assert(BUILD() == ZMESH_ERR_INVAL);
	(void)snprintf(a.htmode, sizeof(a.htmode), "HE999");
	a.set = ZMESH_SET_HTMODE;
	assert(BUILD() == ZMESH_ERR_INVAL);

	memset(&a, 0, sizeof(a));
	a.kind = ZMESH_ACT_TXPOWER;
	assert(BUILD() == ZMESH_ERR_INVAL);
	a.set = ZMESH_SET_TXPOWER;	/* 0 dBm is no level, least of all "low" */
	assert(BUILD() == ZMESH_ERR_INVAL);
	a.set = ZMESH_SET_POWER_LEVEL;
	(void)snprintf(a.power_level, sizeof(a.power_level), "middle");
	assert(BUILD() == ZMESH_OK && strcmp(rid, "pwr_2g_1") == 0);
#undef BUILD
}

static void test_reports(void)
{
	static struct zmesh_node_ir nd;
	static struct tp_peer_ctx peer;
	struct zmesh_mod_host_api host;
	const uint8_t sta[6] = { 0x02, 0, 0, 0, 0, 0x11 };
	uint8_t v[26];
	struct tp_sta_cache *sc;

	/* Auto after fixed: the old channel and width are not shown any more */
	parse_wlan(&nd, "{\"wireless\":{\"wlan_host_5g\":{\"channel\":\"44\",\"bandwidth\":\"EHT160\"}}}");
	assert(nd.radio_count == 1U && nd.radios[0].channel == 44U && nd.radios[0].bw_mhz == 160U);
	assert(nd.radios[0].cfg_known && nd.radios[0].cfg_channel == 44U && nd.radios[0].valid == 0U);
	parse_wlan(&nd, "{\"wireless\":{\"wlan_host_5g\":{\"channel\":\"0\",\"bandwidth\":\"0\"}}}");
	assert(nd.radios[0].channel == 0U && nd.radios[0].bw_mhz == 0U);
	assert(nd.radios[0].cfg_channel == 0U && strcmp(nd.radios[0].cfg_htmode, "auto") == 0);

	/* 0x96: down and up rate apart, band of the BSSID, signal of the old radio dropped */
	nd.radio_count = 2U;
	nd.radios[0].bssid[5] = 0x55U;
	nd.radios[1].band = 0U;
	nd.radios[1].bssid[5] = 0x22U;
	memset(&host, 0, sizeof(host));
	host.now_ms = 1000ULL;
	memset(v, 0, sizeof(v));
	memcpy(v, sta, 6U);
	v[6] = 1U;
	v[7 + 5] = 0x55U;
	tp_wr_be32(v + 17U, 866700U);	/* kbit/s, so no private layout */
	tp_wr_be32(v + 21U, 433300U);
	v[25] = 100U;
	tp_parse_tlv_0x96(&host, &peer, &nd, v, sizeof(v));
	sc = tp_sta_cache_get(&peer, sta, false);
	assert(sc && sc->tx_mbps == 867U && sc->rx_mbps == 433U && sc->signal_dbm == -60);
	assert(strcmp(sc->band, "5G") == 0 && sc->rssi_ms != 0ULL);
	v[7 + 5] = 0x22U;
	v[25] = 255U;
	tp_parse_tlv_0x96(&host, &peer, &nd, v, sizeof(v));
	assert(sc->signal_dbm == 0 && strcmp(sc->band, "2.4G") == 0);

	/* A refusal is shown, and goes away with the next success */
	peer.radio_sent_ms = 5ULL;
	tp_radio_answer(&peer, &nd, false);
	assert(strcmp(nd.tx_status, "radio_failed") == 0 && peer.radio_sent_ms == 0ULL);
	tp_radio_answer(&peer, &nd, true);
	assert(nd.tx_status[0] == '\0');
}

int main(void)
{
	struct zmesh_mod_host_api host;
	int n;

	memset(&host, 0, sizeof(host));
	(void)snprintf(host.ssid, sizeof(host.ssid), "Home");
	(void)snprintf(host.passphrase, sizeof(host.passphrase), "pass-2g-123");
	host.akm_mask = ZMESH_AKM_PSK2_SAE;

	/* Unified: both bands and wlan_bs on the 2.4G values, bs on */
	n = tp_build_wireless_json(&host, false, false, false, g_buf, sizeof(g_buf));
	assert(n > 0);
	assert(strstr(g_buf, "\"wlan_bs\":{\"bs_enable\":\"1\"") != NULL);
	assert(strstr(g_buf, "\"wlan_host_5g\":{\"enable\":\"1\",\"ssid\":\"Home\"") != NULL);
	assert(strstr(g_buf, "pass-5g") == NULL);

	/* Split band with the 2.4G values on 5G: same SSID, smart connect off (upstream rule) */
	host.split_band = true;
	(void)snprintf(host.ssid_5g, sizeof(host.ssid_5g), "Home");
	(void)snprintf(host.passphrase_5g, sizeof(host.passphrase_5g), "pass-2g-123");
	host.akm_mask_5g = ZMESH_AKM_PSK2_SAE;
	n = tp_build_wireless_json(&host, false, false, false, g_buf, sizeof(g_buf));
	assert(n > 0);
	assert(strstr(g_buf, "\"wlan_bs\":{\"bs_enable\":\"0\"") != NULL);

	/* Own 5G: wlan_host_5g gets it, smart connect off */
	(void)snprintf(host.ssid_5g, sizeof(host.ssid_5g), "Home-5G");
	(void)snprintf(host.passphrase_5g, sizeof(host.passphrase_5g), "pass-5g-456");
	host.akm_mask_5g = ZMESH_AKM_PSK2;
	n = tp_build_wireless_json(&host, false, false, false, g_buf, sizeof(g_buf));
	assert(n > 0);
	assert(strstr(g_buf, "\"wlan_bs\":{\"bs_enable\":\"0\"") != NULL);
	assert(strstr(g_buf, "\"wlan_host_2g\":{\"enable\":\"1\",\"ssid\":\"Home\","
			     "\"ssidbrd\":\"1\",\"encryption\":\"1\",\"key\":\"pass-2g-123\","
			     "\"auth\":\"3\"") != NULL);
	assert(strstr(g_buf, "\"wlan_host_5g\":{\"enable\":\"1\",\"ssid\":\"Home-5G\","
			     "\"ssidbrd\":\"1\",\"encryption\":\"1\",\"key\":\"pass-5g-456\","
			     "\"auth\":\"0\"") != NULL);

	/* M8 layout and the bands-only set follow the same per-band values */
	n = tp_build_wireless_json(&host, true, false, false, g_buf, sizeof(g_buf));
	assert(n > 0 && strstr(g_buf, "\"ssid\":\"Home-5G\"") != NULL);
	n = tp_build_wireless_json(&host, false, false, true, g_buf, sizeof(g_buf));
	assert(n > 0 && strstr(g_buf, "wlan_bs") == NULL);
	assert(strstr(g_buf, "\"wlan_host_5g\":{\"enable\":\"1\",\"ssid\":\"Home-5G\"") != NULL);

	test_radio_actions();
	test_reports();
	printf("test_tpds_bands: OK\n");
	return 0;
}
