Clients
=======

The ``clients`` app is the client registry. Asaas needs a customer with a name and CPF/CNPJ before
it can charge anyone, so a sale must be linked to a client to be charged.

* **CPF/CNPJ validation**: the check digits are verified. The number can be typed with or without
  punctuation; it is stored as digits only and shown formatted (``529.982.247-25``,
  ``11.222.333/0001-81``). Documents are unique.
* **Asaas link**: the first charge creates the customer in Asaas and stores its id in
  ``asaas_customer_id``. Later edits to the client are **not** sent to Asaas automatically.
* **Client page** (``/clientes/<id>/``): total sold, received and open amounts, the client's sales,
  and their open installments.
* A client with sales can't be deleted.

Model
-----

.. autoclass:: clients.models.Client

Validation helpers
------------------

.. autofunction:: clients.models.validate_cpf_cnpj

.. autofunction:: clients.models.is_valid_cpf

.. autofunction:: clients.models.is_valid_cnpj
