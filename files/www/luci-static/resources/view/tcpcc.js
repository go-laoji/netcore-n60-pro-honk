'use strict';
'require view';
'require form';
'require fs';
'require poll';

const currentPath = '/proc/sys/net/ipv4/tcp_congestion_control';

return view.extend({
	load() {
		return Promise.all([
			fs.read_direct(currentPath),
			fs.read_direct('/proc/sys/net/ipv4/tcp_available_congestion_control')
		]);
	},

	render([current, available]) {
		const algorithms = available.trim().split(/\s+/).filter(Boolean);
		const m = new form.Map('tcpcc', 'TCP 拥塞控制',
			'保存并应用后，设置对路由器本机新建的 TCP 连接生效。已有连接和仅经路由器转发的连接不受影响。');
		const s = m.section(form.NamedSection, 'main', 'tcpcc');
		const status = E('strong', {}, current.trim());
		const actual = s.option(form.DummyValue, '_current', '当前生效算法');
		actual.renderWidget = () => status;
		poll.add(() => fs.read_direct(currentPath).then(value => {
			status.textContent = value.trim();
		}));

		const choice = s.option(form.ListValue, 'algorithm', '默认算法',
			algorithms.includes('bbr') ? '仅列出内核已注册的算法。' :
				'内核尚未注册 BBR，请检查 kmod-tcp-bbr 是否已安装并加载。');
		choice.rmempty = false;
		for (const name of algorithms)
			choice.value(name, name.toUpperCase());

		return m.render();
	}
});
