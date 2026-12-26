/* global blueprintsSettings */

$(document).ready(function () {
    "use strict";

    var userRequestListUrl = blueprintsSettings.userRequestListUrl;
    function cancelRequestUrl(id) {
        return blueprintsSettings.cancelRequestUrl.replace("12345",id);
    }
    var dataTablesPageLength = blueprintsSettings.dataTablesPageLength;
    var dataTablesPaging = blueprintsSettings.dataTablesPaging;
    var csrfToken = blueprintsSettings.csrfToken;
    var viewRequestModalUrl = blueprintsSettings.viewRequestModalUrl;
    var maxRunsText = blueprintsSettings.translation.maxRuns;
    var requestInfoText = blueprintsSettings.translation.requestInfo;
    var markRequestCancelledText = blueprintsSettings.translation.markRequestCancelled;

    /* dataTable def */
    $("#table-user-requests").DataTable({
        ajax: {
            url: userRequestListUrl,
            dataSrc: "",
            cache: false,
        },

        // the widths can't be calculated while the tab is hidden
        autoWidth: false,

        columns: [
            { data: "type_icon" },
            { data: "type_name" },
            {
                className: "text-end",
                data: "runs",
                render: function (data, type) {
                    if (data !== "") {
                        return data;
                    }
                    // no runs given means as many as possible
                    return type === "sort" || type === "type"
                        ? Number.MAX_SAFE_INTEGER
                        : maxRunsText;
                },
            },
            { data: "owner_name" },
            {
                className: "text-end",
                data: "request_id",
            },
            // hidden columns,
            {
                data: "status",
            },
            {
                data: "status_display",
            },
            {
                data: "owner_type",
            },
        ],

        lengthMenu: [
            [10, 25, 50, 100, -1],
            [10, 25, 50, 100, blueprintsSettings.translation.all],
        ],

        paging: dataTablesPaging,

        pageLength: dataTablesPageLength,

        columnDefs: [
            { sortable: false, targets: [0, 4] },
            { visible: false, targets: [5, 6, 7] },
            {
                // The `data` parameter refers to the data for the cell (defined by the
                // `data` option, which defaults to the column being worked with, in
                // this case `data: 0`.
                render: function (data, type, row) {
                    if (type === "display") {
                        var buttons =
                            '<button class="btn btn-secondary btn-sm btn-square me-1" data-bs-toggle="modal" data-bs-target="#modalViewRequestContainer" data-ajax_url="' +
                            viewRequestModalUrl +
                            "?request_id=" +
                            data +
                            '" aria-label="' + requestInfoText + '" title="' + requestInfoText + '"><span class="fas fa-info"></span></button>';
                        buttons +=
                            '<form method="post" class="inline" action="' + cancelRequestUrl(data) + '">' +
                            csrfToken +
                            '<button type="submit" class="btn btn-danger btn-sm btn-square" aria-label="' + markRequestCancelledText + '" title="' + markRequestCancelledText + '"><span class="fas fa-xmark"></span></button></form>';
                            return buttons;
                    }

                    return data;
                },
                targets: [4],
            },
            {
                render: function (data, type, row) {
                    if (type === "display") {
                        if (row.owner_type === "corporation") {
                            return '<span class="fas fa-briefcase"></span> ' + data;
                        } else if (row.owner_type === "character") {
                            return '<span class="fas fa-user"></span> ' + data;
                        } else {
                            return "";
                        }
                    }

                    return data;
                },
                targets: [3],
            }
        ],

        order: [
            [5, "asc"],
            [1, "asc"],
        ],
        drawCallback: function (settings) {
            var api = this.api();
            var rows = api.rows({ page: "current" }).nodes();
            var last = null;

            api.column(6, { page: "current" })
                .data()
                .each(function (group, i) {
                    if (last !== group) {
                        $(rows)
                            .eq(i)
                            .before('<tr class="tr-group fw-bold bg-secondary"><td colspan="5">' + group + "</td></tr>");

                        last = group;
                    }
                });
        },
    });
});
