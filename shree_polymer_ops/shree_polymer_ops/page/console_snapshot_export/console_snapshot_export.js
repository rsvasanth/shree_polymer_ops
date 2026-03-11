
frappe.pages['console-snapshot-export'].on_page_load = function (wrapper) {
    var page = frappe.ui.make_app_page({
        parent: wrapper,
        title: 'Console Snapshot Export',
        single_column: true
    });

    // Page Header
    page.set_primary_action('Download Snapshot', () => {
        generate_snapshot();
    }, 'octicon octicon-cloud-download');

    page.add_inner_button('Generate Snapshot Info', () => {
        get_snapshot_info();
    });

    // Page Content Container
    let container = $(`<div class="snapshot-container" style="padding: 20px;">
		<div class="info-section alert alert-info" style="margin-bottom: 20px;">
			<p><strong>Offline Stock Snapshot</strong></p>
			<p>Use this tool to generate a full stock snapshot for the Console application. This is recommended when delta synchronization is slow or failing due to large data volumes.</p>
		</div>
		<div id="snapshot-stats" style="display: none;">
			<table class="table table-bordered">
				<thead>
					<tr>
						<th>Metadata</th>
						<th>Value</th>
					</tr>
				</thead>
				<tbody id="stats-body"></tbody>
			</table>
		</div>
		<div id="snapshot-status" style="margin-top: 20px;"></div>
	</div>`).appendTo(page.main);

    function get_snapshot_info() {
        frappe.call({
            method: 'shree_polymer_ops.snapshot_export.get_snapshot_info',
            callback: function (r) {
                if (r.message) {
                    let info = r.message;
                    let stats_body = $('#stats-body').empty();

                    // Populate stats table
                    [
                        ['Total Batch Records', info.meta.record_count],
                        ['Total Bin Records', info.meta.bin_count],
                        ['Export Time', info.meta.exported_at],
                        ['Estimated Size', info.size_kb.toFixed(2) + ' KB'],
                        ['Source Site', info.meta.site]
                    ].forEach(row => {
                        stats_body.append(`<tr><td>${row[0]}</td><td>${row[1]}</td></tr>`);
                    });

                    $('#snapshot-stats').fadeIn();
                    frappe.show_alert({ message: __('Info generated'), indicator: 'green' });
                }
            }
        });
    }

    function generate_snapshot() {
        frappe.show_alert({ message: __('Generating snapshot file... Please wait.'), indicator: 'blue' });

        // Use fetch for streaming/file download
        const url = frappe.urllib.get_full_url('/api/method/shree_polymer_ops.snapshot_export.generate_web_snapshot');

        fetch(url, {
            method: 'GET',
            headers: {
                'X-Frappe-CSRF-Token': frappe.csrf_token
            }
        })
            .then(response => {
                if (!response.ok) throw new Error('Generation failed');
                return response.blob();
            })
            .then(blob => {
                const url = window.URL.createObjectURL(blob);
                const a = document.createElement('a');
                a.style.display = 'none';
                a.href = url;
                // Extract filename from response header if possible, or fallback
                a.download = `console_snapshot_${new Date().toISOString().replace(/[:.]/g, '-')}.json.gz`;
                document.body.appendChild(a);
                a.click();
                window.URL.revokeObjectURL(url);
                frappe.show_alert({ message: __('Download started'), indicator: 'green' });
            })
            .catch(err => {
                console.error(err);
                frappe.msgprint(__('Failed to generate snapshot. Check system logs.'));
            });
    }
}
