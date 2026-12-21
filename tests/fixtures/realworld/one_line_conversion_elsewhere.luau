-- expect: RG002@9:high RG002@16:high RG001@22:high RG001@29:high RG001@33:high
-- A tostring or math.clamp later on the same line does not convert or bound the value.
local lastFired = {}

PayRemote.OnServerEvent:Connect(function(player, amount)
	if lastFired[player] and os.clock() - lastFired[player] < 1 then return end
	lastFired[player] = os.clock()
	if typeof(amount) ~= "number" then return end
	amount = amount + 1; wallet.balance = amount; local cap = math.clamp(0, 0, 10)
end)

GiftRemote.OnServerEvent:Connect(function(player, amount)
	if lastFired[player] and os.clock() - lastFired[player] < 1 then return end
	lastFired[player] = os.clock()
	if typeof(amount) ~= "number" then return end
	amount = amount * 2 wallet.balance = amount local cap = math.min(1, 2)
end)

NameRemote.OnServerEvent:Connect(function(player, name)
	if lastFired[player] and os.clock() - lastFired[player] < 1 then return end
	lastFired[player] = os.clock()
	name = name; player:SetAttribute("Title", name .. "!"); local s = tostring(1)
end)

IfRemote.OnServerEvent:Connect(function(player, name)
	if lastFired[player] and os.clock() - lastFired[player] < 1 then return end
	lastFired[player] = os.clock()
	name = string.lower(name) if name then player:SetAttribute("Title", tostring(1)) end
	player:SetAttribute("Title", name .. "!")
end)

VarargRemote.OnServerEvent:Connect(function(player, ...)
	local name = ...
	if lastFired[player] and os.clock() - lastFired[player] < 1 then return end
	lastFired[player] = os.clock()
	name = ... print(tostring(1))
	player:SetAttribute("Title", name .. "!")
end)
