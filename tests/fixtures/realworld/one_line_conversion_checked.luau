-- expect: none
-- The conversion or bound in the assignment itself still counts when more code follows on the line.
local lastFired = {}

PayRemote.OnServerEvent:Connect(function(player, amount)
	if lastFired[player] and os.clock() - lastFired[player] < 1 then return end
	lastFired[player] = os.clock()
	if typeof(amount) ~= "number" then return end
	amount = math.clamp(amount, 0, 10); wallet.balance = amount
end)

NameRemote.OnServerEvent:Connect(function(player, name)
	if lastFired[player] and os.clock() - lastFired[player] < 1 then return end
	lastFired[player] = os.clock()
	name = tostring(name) player:SetAttribute("Title", name .. "!")
end)
