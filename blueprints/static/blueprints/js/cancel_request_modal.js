/* global blueprintsSettings */

$(document).ready(function () {
    "use strict";

    /* show the request of the clicked button in the modal */
    $("#modalCancelRequest").on("show.bs.modal", function (event) {
        const button = $(event.relatedTarget);
        const request = button.closest("table").DataTable().row(button.closest("tr")).data();
        const url = blueprintsSettings.cancelRequestUrl.replace("12345", request.request_id);

        $("#formCancelRequest").attr("action", url);
        $("#cancelRequestBlueprint").text(request.type_name);
        // the server has already escaped the name
        $("#cancelRequestRequestor").html(request.requestor);
    });
});
